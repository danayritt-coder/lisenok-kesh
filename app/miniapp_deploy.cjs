'use strict';

// The official uploader prints its saved token as a CI example after login.
// Hide that example so a setup screenshot does not disclose the token.
function redact(text) {
  return String(text).replace(/(MINI_APPS_ACCESS_TOKEN=)[^\s\u001b]+/g, '$1[hidden]');
}

function run() {
  for (const stream of [process.stdout, process.stderr]) {
    const write = stream.write.bind(stream);
    stream.write = function (chunk, encoding, callback) {
      return write(redact(Buffer.isBuffer(chunk) ? chunk.toString('utf8') : chunk), encoding, callback);
    };
  }
  const production = process.argv.includes('--production');
  // VK may open the development URL for the app owner even after a public release.
  if (production) delete process.env.MINI_APPS_ENVIRONMENT;
  else process.env.MINI_APPS_ENVIRONMENT = 'dev';
  delete process.env.MINI_APPS_APP_ID;
  const config = require('./vk-hosting-config.json');
  config.update_prod = Number(production);
  config.update_dev = 1;
  console.log('Uploading scanner for VK Mini App ' + config.app_id +
    (production ? ' (production + development versions).' : ' (development version).'));
  require('@vkontakte/vk-miniapps-deploy').run(config).catch(() => {
    console.error('Upload failed. Check the preceding VK error.');
    process.exitCode = 1;
  });
}

module.exports = {redact};
if (require.main === module) run();
