'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {redact} = require('../app/miniapp_deploy.cjs');

test('hide the official uploader token example while keeping setup prompts', () => {
  const output = '\u001b[36m > $ env MINI_APPS_ACCESS_TOKEN=TEST_ONLY_SECRET yarn deploy\u001b[0m\n';
  assert.equal(redact(output).includes('TEST_ONLY_SECRET'), false);
  assert.match(redact(output), /MINI_APPS_ACCESS_TOKEN=\[hidden\] yarn deploy/);
  const prompt = 'Please open this url in browser https://oauth.vk.ru/code_auth?code=TEST_ONLY';
  assert.equal(redact(prompt), prompt);
});
