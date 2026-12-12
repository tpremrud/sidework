"""Exercise the real Rex TUI with a local replacement for the cloud and OS opener."""
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[2]
fixtures = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))
stage_app, terminal, read_frame = (fixtures[key] for key in ("stage_app", "terminal", "read_frame"))


def walkthrough(parent):
    app = parent / "sidework"
    app.mkdir()
    stage_app(app)
    # stage_app links this directory; replace the link in the disposable copy only.
    (app / "apps").unlink()
    (app / "apps").mkdir()
    shutil.copyfile(ROOT / "apps/registry.mjs", app / "apps/registry.mjs")
    (app / "apps/archil.mjs").write_text("""
import {appendFile, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {getApp} from './registry.mjs';
const [action, root] = process.argv.slice(2);
const app = await getApp(root);
await appendFile(join(app.dir, 'calls'), action+'\\n');
const path = join(app.dir, 'state.json');
let events = [];
try { events = JSON.parse(await readFile(path)).events; } catch (error) { if (error.code!=='ENOENT') throw error; }
events.push({time:new Date().toISOString(), phase:action, detail:'Fixture '+action});
await writeFile(path, JSON.stringify({status:action==='open'?'running':'stopped',
 url:action==='open'?'http://127.0.0.1:4567/':null,events}));
if (action==='open') {
 let url='http://127.0.0.1:4567/';
 try { url=await readFile(join(app.dir,'fixture-url'),'utf8'); } catch (error) { if (error.code!=='ENOENT') throw error; }
 process.send({type:'preview-ready',url});
}
""")
    (app / "desktop/open-original.mjs").write_text("""
import {appendFile} from 'node:fs/promises';
import {join} from 'node:path';
export async function openOriginal(url) {
 await appendFile(join(process.env.SIDEWORK_DATA_DIR, 'opened'), url+'\\n');
}
""")
    project = parent / "quiet handoff"
    project.mkdir()
    (project / "server.mjs").write_text("// test")
    (project / "sidework-app.json").write_text(json.dumps(dict(name="Notebook",image="node:24",
        command="node server.mjs",port=3456,files=["server.mjs"])))
    library = parent / "library"
    width,height=80,24
    with terminal(app,library,width,height) as fd:
        def wait(needle):
            return read_frame(fd,width,height,lambda frame:needle in frame)
        wait("a add app")
        os.write(fd,b"a")
        wait("Add a prepared app")
        os.write(fd, b"\x1b[200~"+os.fsencode(project)+b"\x1b[201~")
        # A long temporary path can wrap in the middle of the folder name.
        tail = ''.join(str(project)[-20:].split())
        read_frame(fd, width, height, lambda frame: tail in ''.join(frame.split()))
        os.write(fd,b"\r")
        wait("Notebook added")
        os.write(fd,b"\r")
        read_frame(fd,width,height,lambda frame:"Opened Notebook." in frame and "s Stop app" in frame)
        wait_open=library/"opened"
        assert wait_open.read_text().splitlines()==["http://127.0.0.1:4567/"]
        os.write(fd,b"s")
        wait("Enter Resume app")
        os.write(fd,b"l")
        wait("Fixture stop")
        os.write(fd,b"\x1b")
        wait("Enter Resume app")
        os.write(fd,b"\r")
        wait("Opened Notebook.")
        assert wait_open.read_text().splitlines()==["http://127.0.0.1:4567/"]*2
        assert next((library/"apps").glob("*/calls")).read_text().splitlines()==["open","stop","open"]
        os.write(fd,b"g")
        wait("Link an existing Codex chat")
    state_path=next((library/"apps").glob("*/state.json"))
    state=json.loads(state_path.read_text())
    state["url"]="http://127.0.0.1:61337/"
    state_path.write_text(json.dumps(state))
    with terminal(app,library,width,height) as fd:
        read_frame(fd,width,height,lambda frame:"Notebook" in frame)
        os.write(fd,b"\r")
        read_frame(fd,width,height,lambda frame:"Opened Notebook." in frame and "s Stop app" in frame)
        assert wait_open.read_text().splitlines()==["http://127.0.0.1:4567/"]*3
        # A malformed reply from the launcher must not reach the system browser.
        (state_path.parent/"fixture-url").write_text("https://example.invalid/")
        os.write(fd,b"\r")
        read_frame(fd,width,height,lambda frame:"preview needs a private tunnel" in frame)
        assert len(wait_open.read_text().splitlines())==3
    print("PASS · register → open → stop → trace → resume → link chat; stale tunnel recovery and URL validation")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp:
        walkthrough(Path(temp))
