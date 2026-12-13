import {existsSync} from 'node:fs';
import {join} from 'node:path';
import {root} from './job-client.mjs';
import {readSmall, sha} from './search-review-data.mjs';

const receipt = join(root, 'experiments/review-disk/receipt.json');
const trace = join(root, 'experiments/review-disk/trace.json');
const receiptPin = '1df1e68549ec4812a450b6f6dd158368cf190a978f000189a2461ce1821888a7';
const tracePin = '248139f9a75a4881b3ea33bd7ce5397254c7219b0b6dd3a7b39aadb8434319ee';
export const diskInstalled = existsSync(receipt) || existsSync(trace);

// Read only this recorded pair. Bind the local rule to its recorded job and the last job to the first grade.
export function readDisk(result) {
  try {
    const summary = readSmall(receipt), evidence = readSmall(trace);
    if (sha(summary) !== receiptPin || sha(evidence) !== tracePin) return null;
    const record = JSON.parse(summary), log = JSON.parse(evidence);
    const {archil, historical} = record;
    const [old, next, original, narrow] = log.jobs;
    const uploads = Object.values(log.inputs).reduce((total, file) => total + file.size, 0);
    const boots = log.jobs.map(job => job.reply.boot);
    const valid = record.status === 'verified' && result.run_id === historical.run_id
      && result.input_sha256 === historical.packet_sha256 && result.source_rows_sha256 === historical.rows_sha256
      && result.urgent_losses === historical[result.rule].losses && result.reverse_gains === historical[result.rule].gains
      && new Set(boots).size === archil.worker_count && boots.every((id, i) => archil.boots[i] === id)
      && uploads === archil.source_upload_bytes && Buffer.byteLength(JSON.stringify(narrow.reply)) === archil.regrade_reply_bytes
      && narrow.reply.parent === sha(JSON.stringify(original.reply.result) + '\n')
      && [original, narrow].every(job => job.mounts.every(mount => mount.read_only)
        && job.reply.result.artifacts[0] === old.reply.result.sha && job.reply.result.artifacts[1] === next.reply.result.sha
        && job.reply.result.queue === record.study.queue_sha256 && job.reply.result.responses === record.study.responses_sha256);
    return valid ? {record, log} : null;
  } catch {
    return null;
  }
}

export function diskDetail(add, {record, log}) {
  const {archil, historical, study} = record;
  const {priority, irrelevant} = historical;
  add('Archil Disk · Recorded check', 'title');
  add(record.completed_at.slice(0, 16).replace('T', ' ') + ' UTC', 'muted');
  add(archil.worker_count + ' distinct boots');
  add('2 jobs saved the first picks.');
  add('2 read-only jobs checked both.');
  add('Losses ' + priority.losses + ' → ' + irrelevant.losses, 'label');
  add('Gains ' + priority.gains + ' → ' + irrelevant.gains, 'label');
  add('Fresh check · Narrower rule', 'title');
  add(archil.regrade_model_calls + ' new model calls');
  add(archil.regrade_upload_bytes + ' source bytes uploaded');
  add(archil.regrade_reply_bytes + ' bytes of JSON returned');
  add('Initial upload · ' + Object.keys(log.inputs).length + ' files', 'title');
  add(archil.source_upload_bytes.toLocaleString('en-US') + ' bytes staged once');
  add('');
  add('The last worker read both saved files after the earlier jobs exited. It checked the previous grade before applying the narrower rule.');
  add('The JSON size excludes the final newline and transport overhead.');
  add('The controller requested a block on outbound traffic. This view reads local records only.');
  add('Cleanup · ' + log.cleanup.deleted + ' objects removed');
  add(log.cleanup.remaining + ' left · ' + log.cleanup.incomplete_uploads + ' pending uploads');
  add('');
  add('Separate US trial · Withheld', 'title');
  add('The controller supplied ' + study.delivered + ' saved model replies. Archil checked them. ' + study.valid + ' were valid.');
  add('Incomplete · ' + study.complete + ' of ' + study.pairs + ' pairs');
  add('Disk first grade · SHA-256', 'label');
  add(log.jobs[3].reply.parent);
  add('Receipt · SHA-256', 'label');
  add(receiptPin);
  add('Trace · SHA-256', 'label');
  add(tracePin);
}
