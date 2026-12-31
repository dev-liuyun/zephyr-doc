# 阅读统计

仅在生产域名 zephyr.lyiot.cn 采集。未绑定存储时接口返回 204，页面隐藏数字并停止本页采样。

## PostgreSQL

在 EdgeOne Makers 创建专用数据库，运行 [setup.sql](setup.sql)，然后使用前缀 READERS 绑定 zephyr-doc 项目。绑定后检查以下服务端环境变量。

- `READERS_URL` 填数据库 Data API 地址，可带 /rest/v1。
- `READERS_SECRET_KEY` 填数据库服务端私钥（sk_）。仅供函数使用，不写入前端、仓库或构建产物。建议为本站单独创建数据库。

按现有流程重新构建各版本并部署 dist 根目录，保留 edge-functions 目录。部署后检查 /api/readers 的 POST 响应只含 online 和 visits。建议在边缘侧对该路径限流。该接口接受浏览器上报，Origin 检查无法阻止伪造数据，数字仅作趋势参考。

运行 [report.sql](report.sql) 查看近 30 天页面浏览排行和小节阅读采样排行。页面路径包含版本号，例如 4.5.0/kernel/index 对应 /4.5.0/kernel/index.html，小节 ID 对应 # 锚点。没有公开的排行接口。

## 临时使用 KV

在同一工作空间创建专用 KV 命名空间 zephyr-readers，绑定到 zephyr-doc，变量名为 READERS_KV。绑定后重新部署，检查接口返回的数字和 KV 中的记录。

- visits 为累计访问，active 为近 90 秒的活跃标识，过期项在下次写入时清理。
- daily_YYYYMMDD_分片号 按北京时间分日，分片号为 0 至 31。值是 JSON 对象，键为版本和页面路径（小节另外带 #锚点），值为 [访问次数, 阅读采样次数]。
- KV 使用最终一致性，并发写入可能覆盖，数字可能短暂回退。每次上报需要 3 次读和 2 至 3 次写，注意工作区额度。
- 同时配置时优先使用 PostgreSQL。两套存储不会自动同步，切换前需备份并迁移总数及历史汇总。

## 统计口径

- 累计访问按可见页面的首次打开计数，刷新会再计一次。排除搜索页、索引页 genindex、404、启用 DNT 或 GPC 的浏览器及未加载脚本的访问。上线前数据不追溯。
- 在线按最近 90 秒上报的随机标识去重。同一浏览器同源标签页通过 localStorage 共享标识，超过 90 秒未更新后新页面不复用旧值。禁用存储时按标签计。活跃表只存标识和最后上报时间，过期记录在下次请求时清理。
- 每连续可见约 30 秒采样一次视口上方 35% 处的小节。后台标签暂停，停留不足一次采样间隔可能漏计，静置的前台页面仍会采样。采样多可能表示反复查阅、篇幅长或难理解，结合浏览量判断。
- 按北京时间每日汇总，汇总表不含读者标识。请求体不含搜索词、完整网址或来源，统计表不写 IP。托管平台请求日志由平台另行管理。

参考 [Edge Functions](https://pages.edgeone.ai/document/edge-functions)、[PostgreSQL Data API](https://pages.edgeone.ai/document/postgresql-quick-start) 和 [访问权限](https://pages.edgeone.ai/document/postgresql-permissions-and-security)。
