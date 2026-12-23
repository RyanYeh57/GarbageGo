const fs = require('node:fs')
const { execFileSync } = require('node:child_process')
const { stripVTControlCharacters } = require('node:util')

const tabs = { R: '推薦', M: '地圖', C: '問清運' }
const ids = Object.keys(tabs).flatMap(tab => [1,2,3].map(n => tab + '0' + n))
const states = ['通過','失敗','略過','未執行']
const colors = ['#087b67','#c73c37','#c69019','#8394ab']
const run = process.env.GITHUB_RUN_ID || String(Date.now())
if (!/^\d+$/.test(run)) throw new Error('無效的執行編號')
const dir = 'report/' + run
const escape = text => stripVTControlCharacters(String(text)).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const mode = id => ['R01','M01'].includes(id) ? 'Live' : 'Mock'
const seconds = ms => (ms / 1000).toFixed(2) + ' 秒'

function steps(items) {
  return items.map(s => {
    const label = ['test.step','pw:api','expect'].includes(s.category)
      ? '<li>' + escape(s.title) + ' · ' + seconds(s.duration) + (s.error ? ' ✗' : ' ✓') + '</li>' : ''
    return label + steps(s.steps)
  }).join('')
}

class Reporter {
  cases = new Map()
  problems = []

  onBegin(config, suite) {
    const list = suite.allTests().map(t => t.title.slice(0,3))
    if (list.length !== 9 || ids.some(id => !list.includes(id))) this.problems.push('未完整選取九個唯一案例')
  }

  onError(error) { this.problems.push(error.message || '執行環境異常') }

  onTestEnd(test, result) {
    const id = test.title.slice(0,3)
    const reason = result.errors.map(e => e.message || e.value).join('\n')
    const interrupted = result.status === 'interrupted' || /browserType.launch|Executable doesn't exist/.test(reason)
    if (interrupted) this.problems.push('執行中斷或 Chromium 啟動失敗')
    const state = interrupted ? 3 : result.status === 'passed' ? 0 : result.status === 'skipped' ? 2 : 1
    const shot = result.attachments.find(a => a.name === 'screenshot' && a.path)
    this.cases.set(id, { state, reason, shot: shot?.path, title: test.title, duration: result.duration, steps: steps(result.steps) })
  }

  onEnd(result) {
    try {
      fs.mkdirSync(dir, { recursive: true })
      const state = id => this.cases.get(id)?.state ?? 3
      const counts = group => states.map((_, i) => group.filter(id => state(id) === i).length)
      const total = counts(ids)
      const score = total[0] + '/9（' + (100 * total[0] / 9).toFixed(1) + '%）'
      const summary = values => states.map((s,i) => s + ' ' + values[i]).join('　')
      const modes = ['Live','Mock'].map(m => {
        const group = ids.filter(id => mode(id) === m)
        return m + ' ' + counts(group)[0] + '/' + group.length
      }).join('　')
      let sha = process.env.GITHUB_SHA
      if (!sha) {
        try {
          sha = execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim() + '（本機工作目錄，可能含未提交修改）'
        } catch { sha = '本機版本未確認' }
      }
      const info = [
        'GarbageGo 網頁回歸測試　' + score,
        summary(total) + '　' + modes,
        '執行 ' + run + '　Chromium　' + result.startTime.toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}) + ' 臺灣時間　' + seconds(result.duration),
        '測試程式 SHA ' + sha,
        ...new Set(this.problems),
      ]
      const groups = Object.entries(tabs).map(([key,label]) => {
        const values = counts(ids.filter(id => id.startsWith(key)))
        const bars = values.map((v,i) => '<i style="background:' + colors[i] + ';flex:' + v + '"></i>').join('')
        return '<p>' + label + '　' + summary(values) + '</p><div class="bar">' + bars + '</div>'
      }).join('')
      let offset = 0
      const ring = total.map((v,i) => {
        const from = offset
        offset += v * 40
        return colors[i] + ' ' + from + 'deg ' + offset + 'deg'
      }).join(',')
      const details = ids.map(id => {
        const row = this.cases.get(id)
        let photo = ''
        if (row?.shot && fs.existsSync(row.shot)) {
          const name = run + '-' + id + '.png'
          fs.copyFileSync(row.shot,dir + '/' + name)
          photo = '<a href="' + name + '">開啟失敗截圖</a>'
        } else if (state(id) === 1 || state(id) === 3) {
          photo = row ? '未取得截圖，Playwright 未提供可用的畫面附件。' : '案例未執行，無畫面可擷取。'
        }
        return '<details><summary style="border-color:' + colors[state(id)] + '">' + escape(row?.title ?? id + ' ' + mode(id)) +
          '　' + states[state(id)] + '　' + seconds(row?.duration ?? 0) + '</summary><p>預期　' + escape(row?.title.split(' ').slice(2).join(' ') ?? '未載入') +
          '</p><p>實際　' + states[state(id)] + '</p><ol>' + (row?.steps ?? '') + '</ol><pre>' + escape(row?.reason || '') + '</pre>' + photo + '</details>'
      }).join('')
      const html = `<!doctype html><html lang="zh-TW"><meta charset="utf-8"><title>GarbageGo 回歸測試</title>
<style>
body{max-width:920px;margin:4vw auto;padding:0 20px;background:#f4f7fa;color:#213549;font:16px/1.6 system-ui;overflow-wrap:anywhere}
h1{font-size:1.6rem}section,details{margin:14px 0;background:white;border-radius:12px;padding:16px}
summary{cursor:pointer;border-left:6px solid;padding-left:14px;font-weight:bold}
.bar{display:flex;height:10px;border-radius:6px;overflow:hidden}pre{white-space:pre-wrap;color:#9f221f}
section{display:grid;grid-template-columns:minmax(0,1fr) 240px;align-items:center}
@media(max-width:660px){section{grid-template-columns:1fr}}
figure{margin:16px auto;width:160px;height:160px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(${ring})}
b{background:white;border-radius:50%;padding:34px 0;text-align:center;width:100px;font-size:20px}
</style><h1>${escape(info[0])}</h1>${info.slice(1).map(x=>'<p>'+escape(x)+'</p>').join('')}
<section><div>${groups}</div><figure><b>${total[0]}/9</b></figure></section>${details}</html>`
      fs.writeFileSync(dir + '/index.html', html)
      if (process.env.GITHUB_STEP_SUMMARY) {
        const base = process.env.GITHUB_SERVER_URL + '/' + process.env.GITHUB_REPOSITORY
        const path = 'e2e/' + run + '/' + process.env.GITHUB_RUN_ATTEMPT
        const inline = details.replaceAll('href="', 'href="' + base + '/blob/gh-pages/' + path + '/')
        fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, '## ' + info.join('\n\n') + '\n\n' + inline + '\n')
      }
      console.log(info[0], dir + '/index.html')
      if (result.status !== 'passed' || total[0] !== 9 || this.problems.length) return { status: 'failed' }
    } catch (error) {
      console.error('報告保存失敗',error)
      return { status: 'failed' }
    }
  }
}

module.exports = Reporter
if (require.main === module) {
  const reporter = new Reporter()
  reporter.problems.push('環境中斷階段　' + process.argv[2])
  reporter.onEnd({ status: 'failed', startTime: new Date(), duration: 0 })
  process.exitCode = 1
}
