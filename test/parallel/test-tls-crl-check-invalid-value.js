'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// --tls-crl-check only accepts 'leaf' or 'chain'.

const { spawnSyncAndExit } = require('../common/child_process');

spawnSyncAndExit(process.execPath, [
  '--tls-crl-check=always',
  '-e', '',
], {
  status: 9,
  signal: null,
  stderr: /invalid value for --tls-crl-check/,
});
