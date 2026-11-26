'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// With --use-openssl-ca and --tls-crl-check, the CRL stored in SSL_CERT_DIR as
// <hash>.r0 is consulted, so a server certificate it revokes is rejected.

const fixtures = require('../common/fixtures');
const { spawnSyncAndExit } = require('../common/child_process');

spawnSyncAndExit(process.execPath, [
  '--use-openssl-ca',
  '--tls-crl-check=leaf',
  fixtures.path('tls-crl-check-client.js'),
  'agent3',
], {
  env: {
    ...process.env,
    SSL_CERT_DIR: fixtures.path('keys', 'openssl-ca-dir-crl'),
  },
}, {
  status: 1,
  signal: null,
  stdout: 'CERT_REVOKED',
  trim: true,
});
