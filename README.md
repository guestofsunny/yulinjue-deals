# 羽林决低价活动看板

自动抓取 [yulinjue.com](https://www.yulinjue.com/) 最近 5 天、**每天尚未开始的、非会员（游客）价格最低 50 场**活动，展示距离（蓟门桥 / 复兴门 / 国贸 / 马甸桥 / 草桥 五个预设出发地）、报名情况、AA 费用等信息。

## 打开看板

GitHub Pages 地址（开启 Pages 后可用）：

**https://guestofsunny.github.io/yulinjue-deals/**

数据由 GitHub Actions 每天 **北京时间 06:00 / 10:00 / 14:00 / 18:00 / 20:00** 自动抓取并更新，页面本身是静态的，打开时读取仓库里的 `data/activities.js`。

## 手动更新数据

1. 打开仓库的 Actions 页面：https://github.com/guestofsunny/yulinjue-deals/actions/workflows/update-data.yml
2. 点击右侧 **Run workflow** → 选择 `main` 分支 → 再次点击 **Run workflow**
3. 等待约 1 分钟，工作流会自动抓取并把最新数据提交回仓库，刷新看板即可看到新数据

页面右上角也有「手动更新」快捷入口（需登录 GitHub）。

## 数据更新机制

- 工作流文件：`.github/workflows/update-data.yml`
- 触发方式：`push`（推送代码后自动抓一次）、定时 `0 22,2,6,10,12 * * *`（UTC，22:00 对应次日北京时间 06:00，其余依次对应 10:00 / 14:00 / 18:00 / 20:00）、手动 `workflow_dispatch`
- 抓取脚本：`fetch_activities.py`（依赖 `requests`、`beautifulsoup4`）
- 输出文件：
  - `data/activities.json`：完整数据
  - `data/activities.js`：网页直接加载的数据（`window.ACTIVITY_DATA = {...};`）
  - `data/venues.json`：涉及的球馆列表

> 注意：GitHub 定时任务是"尽量按时"执行，高峰期可能延迟几分钟；若仓库长期（约 60 天）没有任何提交，GitHub 会自动暂停定时任务，手动跑一次 Run workflow 即可恢复。

## 本地运行（可选）

本地运行的是**带后端的版本**：每次打开页面都会现场抓取最新数据，而不是读取仓库里的静态数据。

```bash
git clone https://github.com/guestofsunny/yulinjue-deals.git
cd yulinjue-deals
pip install requests beautifulsoup4
python server.py
```

然后打开 http://localhost:3000 。服务启动时会自动抓取一次；每次打开页面也会触发现场抓取。

端口可通过环境变量修改，例如 `PORT=8080 python server.py`。

## 以后如何修改代码

1. 在本地项目目录修改 `index.html`、`server.py`、`fetch_activities.py` 或工作流文件
2. 提交并推送：

   ```bash
   git add .
   git commit -m "说明本次改动"
   git push
   ```

3. 推送后：
   - **页面外观 / 排序 / 功能改动**：GitHub Pages 会自动用新文件更新看板，刷新即可看到
   - **抓取逻辑改动**：push 后 Actions 会自动按新逻辑重新生成数据（约 1 分钟），也可手动 Run workflow 立即触发
   - **工作流文件改动**：下次定时或手动触发时生效

也可以直接让 WorkBuddy 帮你改：告诉我改什么，我改好后推送到这个仓库。

## 两个版本的区别

| 版本 | 地址 | 数据更新方式 |
| --- | --- | --- |
| GitHub Pages | https://guestofsunny.github.io/yulinjue-deals/ | 每天定时（可手动触发），静态数据 |
| WorkBuddy 在线应用 | https://yulinjue-deals.app.workbuddy.host/?sharecode=MXCO7WPFKW | 每次打开页面现场抓取 |
| 本地 Python 服务 | http://localhost:3000 | 每次打开页面现场抓取 |

GitHub Pages 免费额度只支持静态网页，不能常驻运行 Python 后端，因此无法实现"每次打开页面现场抓取"。如需该能力，请用 WorkBuddy 在线版或本地运行。

## 说明

- 非会员价取活动页的「游客价」；同价时已有报名的活动排在前面
- 排序支持：价格、距离、报名人数、AA 费用（点击表头或排序按钮，可切换升降序）
- AA 费用区分：全场 AA、球费 AA、否
- 距离为 GCJ-02 直线距离 × 1.35 的驾车估算值，仅供参考，实际路线请以地图导航为准
