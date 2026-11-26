'use strict';

// Starts a TLS server using the fixture certificate named by the first
// argument and connects to it with the default CA store. Prints 'ok' when the
// handshake succeeds, or the verification error code when it fails.

const fixtures = require('../common/fixtures');
const tls = require('tls');

const name = process.argv[2];
const server = tls.createServer({
  key: fixtures.readKey(`${name}-key.pem`),
  cert: fixtures.readKey(`${name}-cert.pem`),
}, (socket) => socket.end());

server.listen(0, () => {
  const client = tls.connect({
    port: server.address().port,
    checkServerIdentity: () => undefined,
  }, () => {
    console.log('ok');
    client.end();
    server.close();
  });
  client.on('error', (err) => {
    console.log(err.code);
    server.close();
    process.exitCode = 1;
  });
});
