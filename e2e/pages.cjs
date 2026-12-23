const fs = require('node:fs')
const path = require('node:path')

function stageReport(source, site, run, attempt) {
  if (![run, attempt].every(value => /^[1-9]\d*$/.test(value))) throw Error('無效的執行編號')
  const names = fs.readdirSync(source, { withFileTypes: true })
    .filter(entry => entry.isFile()).map(entry => entry.name)
  if (!names.includes('index.html')) throw Error('找不到報告首頁')
  const relative = 'e2e/' + run + '/' + attempt
  const dest = path.join(site, relative)
  fs.mkdirSync(path.dirname(dest), { recursive: true })
  fs.mkdirSync(dest)
  for (const name of names) {
    if (name === 'index.html' || new RegExp('^' + run + '-[RMC]0[123]\\.png$').test(name))
      fs.copyFileSync(path.join(source, name), path.join(dest, name))
  }
  return relative
}

module.exports = { stageReport }
if (require.main === module) {
  const { GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GITHUB_OUTPUT } = process.env
  const relative = stageReport('incoming', 'site', GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT)
  fs.appendFileSync(GITHUB_OUTPUT, 'relative=' + relative + '\n')
}
