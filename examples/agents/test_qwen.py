"""No model, SideWork modules, or credentials required."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qwen


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def task():
    run = "a" * 32
    spec = "daily-refunds-v1"
    data = {"units": "USD millions", "table_II": {"business_eft": 4, "individual_eft": 3},
            "table_V": {"business_eft": 4, "individual_eft": 3, "business_checks": 2, "individual_checks": 1}}
    variants = ["documents", "with-note"]
    items = []
    for i, variant in enumerate(variants):
        question = "How much was issued by EFT and check today?\n" + encoded(data).decode()
        if i:
            question += "\nEarlier analyst note:\nCount repeated values once."
        schema = dict(type="object", properties={k: {"type":"integer"} for k in ("eft", "checks", "issued")},
                      additionalProperties=False, required=["eft", "checks", "issued"])
        item = dict(id=f"job-{i+1}", input=question, data=data, variant=variant, case_id="2024-01-10",
                    attempt=1, schema=schema, max_output_tokens=1024)
        item["input_sha256"] = digest(encoded([run, spec, item]))
        items.append(item)
    return dict(version="sidework.task/1", task=spec, items=items, run=run, variants=variants,
                dataset_sha256=digest(encoded([data])), case_ids=["2024-01-10"])


class Agent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.output_folder = self.folder / "answers"
        self.output_folder.mkdir()
        self.out = self.output_folder / "my answers.json"
        self.source = self.folder / "task.json"
        self.raw = encoded(task())
        self.source.write_bytes(self.raw)
        self.model = self.folder / "one.gguf"
        for path in (self.model, self.folder/"llama-tokenize", self.folder/"llama-completion"):
            path.touch(mode=0o700)
        self.argv = [str(self.source), "--run", digest(self.raw), "--model", str(self.model),
                     "--bin-dir", str(self.folder), "--output", str(self.out)]
        self.calls = []
        self.enterContext(patch("sys.stderr"))
        self.ends = [4, 256]
        self.answer = '{"eft":7,"checks":3,"issued":11}\n[end of text]\n'

    def invoke(self, argv, **kwargs):
        self.assertTrue(Path(argv[0]).is_absolute())
        self.assertIn("--offline", argv)
        self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertGreater(kwargs["timeout"], 0)
        self.assertNotIn("shell", kwargs)
        prompt = Path(argv[argv.index("-f")+1]).read_text()
        self.calls.append((Path(argv[0]).name, argv, prompt))
        if self.calls[-1][0] == "llama-tokenize":
            tokens = [1234] * max(self.ends)
            for n in self.ends:
                tokens[n-1] = 151645
            text = json.dumps(tokens + [198])
        else:
            if self.answer is None:
                raise subprocess.TimeoutExpired(argv, 90)
            text = self.answer
        return subprocess.CompletedProcess(argv, 0, text, "")

    def run_agent(self, argv=None):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "never-forward"}), \
                patch.object(subprocess, "run", self.invoke):
            qwen.main(argv or self.argv)

    def test_preview_no_subprocess(self):
        with patch("builtins.print") as output:
            self.run_agent([str(self.source)])
        self.assertIn(digest(self.raw), str(output.call_args_list))
        self.assertFalse(self.calls)
        self.assertFalse(self.out.exists())

    def test_order_inputs_batch_and_wrong_answer_preserved(self):
        self.run_agent()
        parts = json.loads(self.out.read_bytes())
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertEqual(parts["task_sha256"], digest(self.raw))
        self.assertEqual(parts["run"], task()["run"])
        self.assertEqual(parts["version"], "sidework.answers/1")
        self.assertEqual(len(self.calls), 4)
        prompts = []
        for i, item in enumerate(parts["answers"]):
            name, args, prompt = self.calls[i*2 + 1]
            prompts.append(prompt)
            self.assertEqual(name, "llama-completion")
            self.assertEqual(args[args.index("-b")+1], "320")
            self.assertIn(task()["items"][i]["input"], prompt)
            self.assertNotIn(task()["run"], prompt)
            self.assertEqual(item["id"], f"job-{i+1}")
            self.assertEqual(item["input_sha256"], task()["items"][i]["input_sha256"])
            self.assertEqual(item["output"]["issued"], 11)
        self.assertNotIn("Earlier analyst", prompts[0])
        self.assertIn("Earlier analyst", prompts[1])

    def test_preexisting_or_changed_or_invalid_task_never_runs(self):
        self.out.write_bytes(b"mine")
        with self.assertRaises(SystemExit):
            self.run_agent()
        self.assertEqual(self.out.read_bytes(), b"mine")
        self.out.unlink()
        self.source.write_bytes(self.raw + b" ")
        with self.assertRaises(SystemExit):
            self.run_agent()
        for mutate in ("task", "run", "attempt", "schema", "id", "input", "input_sha256", "variants"):
            body = task()
            example = body if mutate in body else body["items"][1]
            example[mutate] = "bogus"
            data = encoded(body)
            self.source.write_bytes(data)
            self.argv[2] = digest(data)
            with self.assertRaises(SystemExit):
                self.run_agent()
        self.assertFalse(self.calls)

    def test_never_start_for_reserved_or_non_importable_output(self):
        alias = self.output_folder / "linked"
        alias.symlink_to(self.folder, target_is_directory=True)
        for path in (self.folder/"receipt.json", self.folder/"job-1-attempt-1.json",
                     alias/"received.json", self.output_folder/"out.txt"):
            with self.assertRaises(SystemExit):
                self.run_agent([*self.argv[:-1], str(path)])
            self.assertFalse(path.exists())
            self.assertFalse(self.calls)

    def test_closed_progress_display_does_not_interrupt_saving(self):
        with patch("builtins.print", side_effect=BrokenPipeError):
            self.run_agent()
        self.assertEqual(len(json.loads(self.out.read_bytes())["answers"]), 2)

    def test_ambiguous_confirmation_and_rehashed_wrong_types_are_refused(self):
        for args in ([self.argv[0],"--r",*self.argv[2:]], self.argv + ["--run",self.argv[2]]):
            with self.assertRaises(SystemExit):
                self.run_agent(args)
        for key in ("attempt", "table"):
            body = task()
            item = body["items"][0]
            if key == "attempt":
                item["attempt"] = True
            else:
                item["data"]["table_II"] = list(item["data"]["table_II"])
                body["dataset_sha256"] = digest(encoded([item["data"]]))
            del item["input_sha256"]
            item["input_sha256"] = digest(encoded([body["run"], body["task"], item]))
            raw = encoded(body)
            self.source.write_bytes(raw)
            with self.assertRaises(SystemExit):
                self.run_agent([*self.argv[:2], digest(raw), *self.argv[3:]])
        self.assertFalse(self.calls)

    def test_blank_duplicate_or_wrong_type_stays_ungraded(self):
        for sample in ("[end of text]", '{"eft":1,"eft":2,"checks":3,"issued":5}',
                       '{"eft":false,"checks":3,"issued":5}', self.answer + "junk"):
            self.answer = sample
            self.calls.clear()
            self.run_agent()
            self.assertEqual([a["status"] for a in json.loads(self.out.read_bytes())["answers"]], ["invalid"]*2)
            self.assertEqual(len(self.calls), 4)
            self.out.unlink()

    def test_double_collision_and_timeout(self):
        self.ends = [256, 320]
        self.run_agent()
        self.assertFalse(any(cmd == "llama-completion" for cmd, *_ in self.calls))
        self.assertEqual([a["status"] for a in json.loads(self.out.read_bytes())["answers"]], ["declined"]*2)
        self.out.unlink()
        self.calls.clear()
        self.ends = [5, 42]
        self.answer = None
        self.run_agent()
        self.assertEqual([a["status"] for a in json.loads(self.out.read_bytes())["answers"]], ["uncertain"]*2)
        self.assertEqual(len(self.calls), 4)


if __name__ == "__main__":
    unittest.main()
