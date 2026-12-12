import test from 'node:test';
import assert from 'node:assert/strict';
import {archilCli} from '../archil-cli.mjs';

const region = 'aws-us-east-1';
const personal = {name: 'personal', region, current: true};
const disk = {name: 'garden', id: 'dsk-0000000089abcdef', organization: 'demo', region: 'us-east-1',
  provider: 'aws', status: 'available', authorizedUsers: [{token: 'NEVER-SHOW'}]};

function fixture(overrides = {}) {
  const seen = [];
  let saved = [personal];
  const run = async (args, signal) => {
    seen.push(args);
    const name = args[0] === '--profile' ? args[1] : null;
    const command = (name ? args.slice(2) : args).join(' ');
    if (command === 'login') {
      saved = [{...personal, current: false}, {name, region, current: true}];
      return {stderr: 'Link https://example.invalid/NEVER-SHOW'};
    }
    const output = {
      '--version': {stdout: '1.19.1\n'},
      'profile list -o json': {stdout: JSON.stringify(saved)},
      whoami: {stderr: '\n  Account  demo\n  Profile  ' + name + '\n  Region   ' + region + '\n  Key      …abcd\n'},
      'disk list -o json': {stdout: JSON.stringify([disk])},
      ['disk get ' + disk.id + ' -o json']: {stdout: JSON.stringify(disk)},
      ...overrides,
    }[command];
    assert.ok(output, command);
    return typeof output === 'function' ? output() : output;
  };
  return {cli: archilCli({env: {}, run}), seen};
}

test('after browser approval pin the new profile, then check the exact regional Disk', async () => {
  const {cli, seen} = fixture();
  const profile = await cli.login();
  assert.match(profile.name, /^sidework-[a-f0-9]+$/);
  const {account, disks} = await cli.browse(profile);
  assert.equal(account, 'demo');
  assert.equal(disks[0].name, 'garden');
  assert.equal(disks[0].region, region);
  assert.equal(disks[0].id, disk.id);
  assert.doesNotMatch(JSON.stringify(disks), /NEVER-SHOW|authorizedUsers/);
  await cli.verify(profile, disks[0]);
  assert.deepEqual(seen.filter(args => args.includes('--profile')), [
    ['--profile', profile.name, 'login'],
    ['--profile', profile.name, 'whoami'],
    ['--profile', profile.name, 'disk', 'list', '-o', 'json'],
    ['--profile', profile.name, 'whoami'],
    ['--profile', profile.name, 'whoami'],
    ['--profile', profile.name, 'disk', 'get', disk.id, '-o', 'json'],
    ['--profile', profile.name, 'whoami'],
  ]);
});

test('browse the existing profile without login or implicit use of the default', async () => {
  const {cli, seen} = fixture({
    'profile list -o json': {stdout: JSON.stringify([personal, {name: 'club', region}])},
    whoami: {stderr: '\n  Profile  club\n  Region   ' + region + '\n  Key      …fe99\n'},
    'disk list -o json': {stdout: '[]'},
  });
  const profile = (await cli.profiles())[1];
  assert.deepEqual(await cli.browse(profile), {account: 'Label unavailable', disks: []});
  assert.ok(!seen.flat().includes('login'));
  assert.ok(seen.some(args => args.join(' ') === '--profile club whoami'));
});

test('reject misleading profile, credential and Disk responses without echoing their contents', async () => {
  const list = 'disk list -o json';
  for (const [command, output] of [
    ['--version', {stdout: 'mount client'}],
    ['profile list -o json', {stdout: JSON.stringify([{...personal, baseUrl: 'https://example.invalid'}])}],
    ['whoami', {stderr: '  Profile  other\n  Region   ' + region}],
    ['whoami', {stderr: '  Profile  personal\n  Profile  personal\n  Region   ' + region}],
    ['whoami', {stderr: '  Profile  personal\n  Region   aws-eu-west-1'}],
    [list, {stdout: '{NEVER-SHOW'}],
    [list, {stdout: JSON.stringify([disk, disk])}],
    ...[{id: 'garden'}, {id: 'DSK-aaaa'}, {id: 'dsk-zz'}, {region: 'eu-west-1'}, {provider: 'gcp'}]
      .map(change => [list, {stdout: JSON.stringify([{...disk, ...change}])}]),
  ]) {
    const {cli, seen} = fixture({[command]: output});
    await assert.rejects(cli.browse(personal), error => !/NEVER-SHOW|https:/.test(error.message));
    assert.ok(!seen.flat().includes('get'));
  }
});

test('never send a key to the profile CLI or start a conflicting login', async () => {
  for (const key of ['ARCHIL_API_KEY','ARCHIL_PROFILE','ARCHIL_BASE_URL','ARCHIL_CONSOLE_URL','ARCHIL_DISK_CONFIG_DIR']) {
    const cli = archilCli({env: {[key]: 'NEVER-SHOW'}, run: assert.fail});
    await assert.rejects(cli.login(), error => error.message.includes(key) && !error.message.includes('NEVER-SHOW'));
    await assert.rejects(cli.profiles(), new RegExp(key));
  }
});

test('keep duplicate names distinct and reject a changed or unavailable Disk on exact get', async () => {
  for (const change of [{id: 'dsk-abcd'}, {region:'us-west-2'}, {organization:'changed'}, {status:'deleting'}]) {
    const {cli} = fixture({
      'disk list -o json': {stdout: JSON.stringify([{...disk,id:'dsk-abcd'},disk])},
      ['disk get ' + disk.id + ' -o json']: {stdout: JSON.stringify({...disk,...change})},
    });
    const {disks} = await cli.browse(personal);
    assert.deepEqual(disks.map(d=>d.id), ['dsk-abcd',disk.id]);
    await assert.rejects(cli.verify(personal, disks[1]), /Disk|region/);
  }
});

test('stop before a shared Disk read if the same profile changes account or key after browsing', async () => {
  for (const [label, suffix] of [['other', 'abcd'], ['demo', 'efgh'], ['demo', '']]) {
    const replies = {};
    const {cli, seen} = fixture(replies);
    const {disks} = await cli.browse(personal);
    replies.whoami = {stderr: '\n  Account  ' + label + '\n  Profile  personal\n  Region   ' + region +
      (suffix ? '\n  Key      …' + suffix : '') + '\n'};
    await assert.rejects(cli.verify(personal, disks[0]), /changed|reply/);
    assert.ok(!seen.flat().includes('get'));
  }
});

test('reject an unsupported shell region before attempting browser login', async () => {
  const cli = archilCli({env: {ARCHIL_REGION:'invalid'}, run: assert.fail});
  await assert.rejects(cli.login(), /ARCHIL_REGION/);
});

test('do not declare success if the profile changes during the exact read', async () => {
  const replies = {
    ['disk get ' + disk.id + ' -o json']: () => {
      replies.whoami = {stderr: '  Account  other\n  Profile  personal\n  Region   ' + region + '\n  Key      …abcd\n'};
      return {stdout:JSON.stringify(disk)};
    },
  };
  const {cli} = fixture(replies);
  const {disks} = await cli.browse(personal);
  await assert.rejects(cli.verify(personal, disks[0]), /changed/);
});

test('do not show another account’s Disk list or let an unrelated profile block login', async () => {
  const replies = {
    'profile list -o json': {stdout:JSON.stringify([personal, {name:'team@local',region},{name:'--unsafe',region}])},
    'disk list -o json': () => {
      replies.whoami = {stderr:'  Account  other\n  Profile  personal\n  Region   ' + region + '\n  Key      …abcd\n'};
      return {stdout:JSON.stringify([disk])};
    },
  };
  const {cli} = fixture(replies);
  assert.deepEqual((await cli.profiles()).map(p => p.name), ['personal','team@local']);
  await assert.rejects(cli.browse(personal), /Profile changed/);
  delete replies['profile list -o json'];
  assert.ok((await cli.login()).name.startsWith('sidework-'));
});
