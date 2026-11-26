'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// With --use-openssl-ca and --tls-crl-check, a CRL concatenated into the
// SSL_CERT_FILE bundle is loaded along with the certificates and used to
// reject a revoked server certificate.

const fixtures = require('../common/fixtures');
const { spawnSyncAndExit } = require('../common/child_process');

spawnSyncAndExit(process.execPath, [
  '--use-openssl-ca',
  '--tls-crl-check=chain',
  fixtures.path('tls-crl-check-client.js'),
  'agent3',
], {
  env: {
    ...process.env,
    SSL_CERT_FILE: fixtures.path('keys', 'ca2-cert-crl-agent3-bundle.pem'),
    SSL_CERT_DIR: fixtures.path('keys', 'openssl-ca-dir-no-crl'),
  },
}, {
  status: 1,
  signal: null,
  stdout: 'CERT_REVOKED',
  trim: true,
});
