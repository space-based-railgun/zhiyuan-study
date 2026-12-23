<div align="center">

# 知源学伴 · ZhiYuan Study

**面向大学生的 AI 学习伙伴**<br>
学习私教 · 课程中心 · 学习画像 · 引导问答

[![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-success)](#技术架构)
[![Self-hosting](https://img.shields.io/badge/self--hosting-friendly-4c8bf5)](#部署)
[![Data](https://img.shields.io/badge/data-stays%20local-2ea44f)](#数据与隐私)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<img src="docs/images/home-v2.png" alt="学习画像" width="880">

</div>

---

## 快速开始

```bat
git clone https://github.com/space-based-railgun/zhiyuan-study.git
cd zhiyuan-study
启动.bat
```

浏览器打开 **<http://127.0.0.1:8765>** 即可。纯 Python 标准库，零依赖、无需构建；不配任何 Key 也能离线使用。

- **Windows 桌面版**：到 [Releases](https://github.com/space-based-railgun/zhiyuan-study/releases/latest) 下载 zip，解压双击 `知源学伴.exe`，数据存 `%APPDATA%\知源学伴`，升级不丢数据
- 详细步骤见 [本机版使用指南](docs/本机版使用指南.md)

---

## v2.0 核心功能

| 模块 | 能做什么 |
|---|---|
| 🏠 **今日学习** | 按到期复习、今日计划与待巩固考点推荐下一步；近七日积分、今日目标、手机底栏 |
| 🧭 **学习私教** | 按错题、掌握度、今日计划和前置知识安排每日热身 / 专练 / 验收；五科 94 道带解析选择题，离线可练可判分，按需请求 AI 点拨 |
| 🎓 **课程中心** | 5 门课 15 单元 47 节课，含先修提示、要点、例题、易错提醒与随堂测验；答对解锁下一课，答错换题重试 |
| 📈 **学习画像** | 近 7 / 30 / 90 天私教与课程作答统计、累计课程进度与复习建议；同服务同账号接续进度，桌面版可导出与合并进度文件 |

**学习工具箱**：AI 引导式问答（五科考点 + 拍照读题）、英语批改、四六级词汇、诊断卷、题库组卷、错题本变式重练、间隔复习、学习计划、讲义生成、BKT 知识追踪、校本资料库、知识图谱、任务积分、学习周报、自我迭代记忆、管理端。

---

## 界面

<table>
<tr>
<td width="50%"><img src="docs/images/course-v2.png" alt="课程中心"><br><sub><b>课程中心</b>：逐课推进、要点与随堂测验</sub></td>
<td width="50%"><img src="docs/images/coach-v2.png" alt="学习私教"><br><sub><b>学习私教</b>：按薄弱点安排每日练习</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/home-v2.png" alt="学习画像"><br><sub><b>学习画像</b>：作答趋势、复习建议与课程进度</sub></td>
<td width="50%"><img src="docs/images/mobile-v2.png" alt="手机端"><br><sub><b>手机端</b>：自适应布局，随时查看画像</sub></td>
</tr>
</table>

---

## AI 接入

| 档位 | 要不要 Key | 能力 |
|---|---|---|
| **离线模式** | 不要 | 知识图谱匹配、规则批改、真题库、词汇与私教练习 |
| **智谱 GLM**（推荐） | 要，免费 | 完整 AI 讲解 / 批改 / 命题 + 免费视觉（拍照读题） |
| **本地 Ollama** | 不要 | 完整 AI，完全离线不联网 |
| **免 Key 兜底** | 不要 | 应急真实 AI 回答，限 1 次 / 45 秒、不能读图 |

侧栏 **「⚙ 接入设置 / API」** 选预设填 Key 即可（只存本机 `config.json`）。主通道失败会自动降级并熔断，不会把主 Key 转发给第三方兜底通道。

---

## 部署

| 方式 | 成本 | 说明 |
|---|---|---|
| 本机运行 | 0 | 双击 `启动.bat` |
| 本机 + 隧道 | 0 | Cloudflare / ngrok 公网地址 → [Windows 工具集](deploy/windows/README.md) |
| Ubuntu VPS | 10–30 元/月 | 一条命令装完 → [Linux VM 部署](deploy/oracle/README.md) |
| 免费容器平台 | 0 | 临时磁盘，需开每日归档 → [自动归档](deploy/archive/README.md) |

> 公网暴露务必设 `ZY_AUTH=1`（账号登录、数据按账号隔离）。

---

## 技术架构

- `server.py`：ThreadingHTTPServer 入口，无框架
- `backend/`：纯标准库，路由 / 存储 / 账号 / 多通道 LLM / 归档 / 私教与课程引擎
- `frontend/`：原生 HTML/CSS/JS 单页应用，无构建、无 node_modules
- `data/`：词库、五科 47 考点知识图谱、题库、评分规则与运行时数据

取舍：**零依赖**、**无构建**、**数据在磁盘**（JSON 即数据库，备份=复制文件夹）、**可降级**（模型挂了仍可用离线规则）。

---

## 数据与隐私

| 内容 | 位置 |
|---|---|
| 学习数据 | `data/db/`（桌面版 `%APPDATA%\知源学伴`） |
| AI 配置（含 Key） | `config.json` |
| 会话签名密钥 | `data/db/.secret`（自动生成） |

`config.json`、`data/db/`、`.env` 均在 `.gitignore` 中，不会入库。备份可在界面「⚙ 接入设置 → ⬇ 备份数据」导出 zip。

---

## 测试与文档

```bat
py -3 scripts\smoke_test.py         # 后端全链路（离线）
py -3 scripts\test_study_flow.py    # 学习流程与进度合并
py -3 scripts\http_test.py          # HTTP 端到端
```

- [本机版使用指南](docs/本机版使用指南.md) · [管理端与桌面版](docs/管理端与桌面版.md) · [更新日志](CHANGELOG.md)
- [Linux VM 部署](deploy/oracle/README.md) · [Windows 工具集](deploy/windows/README.md) · [每日自动归档](deploy/archive/README.md)

---

## 许可证

**MIT License**（见 [LICENSE](LICENSE)）。第三方词库与真题来源见 [NOTICE](NOTICE)。
