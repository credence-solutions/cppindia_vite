import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('./StaffView.vue', import.meta.url), 'utf8')

test('deactivate and reset 2FA go through ConfirmDialog', () => {
  assert.match(src, /import ConfirmDialog from '@\/components\/dashboard\/ConfirmDialog\.vue'/)
  assert.match(src, /<ConfirmDialog v-if="dialog\?\.kind === 'deactivate'"/)
  assert.match(src, /<ConfirmDialog v-if="dialog\?\.kind === 'reset2fa'"/)
  // the row buttons open the dialog rather than calling the API directly
  assert.doesNotMatch(src, /@click="reset2fa\(u\)"/)
  assert.doesNotMatch(src, /@click="change\(u, \{ is_active: !u\.is_active \}\)"/)
})
