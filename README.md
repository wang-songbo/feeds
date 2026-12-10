# feeds

为没有提供 RSS 的网站生成的非官方 Atom 订阅源，由 GitHub Actions 每小时更新，发布在 GitHub Pages 上。

| 订阅源 | 地址 | 来源 |
|---|---|---|
| Thinking Machines Lab – Connectionism | `https://wang-songbo.github.io/feeds/tml-blog/feed.xml` | https://thinkingmachines.ai/blog/ |
| Alignment Science Blog (Anthropic) | `https://wang-songbo.github.io/feeds/ant-alignment-blog/feed.xml` | https://alignment.anthropic.com/ |

## 结构

```
build.py              入口：生成全部（或指定的）订阅源，以及 docs/index.html
feedkit/core.py       通用部分：抓取、读取文章页元数据、确定日期、状态、输出 Atom
sites/<name>.py       每个网站一个适配器，只负责把列表页解析成 Post 列表
sites/__init__.py     适配器登记表
state/<slug>.json     每篇文章第一次被发现的时间、已读取的元数据
docs/<slug>/feed.xml  生成的订阅源（GitHub Pages 发布 docs/）
tests/<slug>/         离线测试用的网页快照
```

## 新增一个网站

1. 写 `sites/<name>.py`：继承 `Site`，填好 `slug`、`title`、`home`、`min_entries`，实现 `parse_index(html) -> list[Post]`。
   列表页上能拿到什么就填什么（`summary`、`authors`、`published`、`month`），拿不到的由文章页元数据补全。
2. 在 `sites/__init__.py` 里登记。
3. 本地试跑：`python build.py <slug>`。

## 工作方式

- 每篇文章页只读取一次（失败最多重试 3 次），取 JSON-LD、Distill front matter 和 meta 标签里的发布日期、作者、摘要、配图，结果存在 `state/`。
- **日期**，按优先顺序：列表页给的日期（文章页给出同一天的具体时间时用后者）→ 文章页给的日期 → 第一次发现的时间。一个源刚建立时就已存在、又没有日期的旧文章，用列表页所标月份内的一个时间，并保持列表顺序。
- 输出文件只由内容决定，没有变化时不会提交，也不会重新部署。
- 某个网站解析出的条目少于 `min_entries`（多半是网站改版了），这个源本次不发布，运行标红并发邮件提醒；其他源照常更新。
- 每次运行都会通过 API 重新启用 workflow，避免公开仓库 60 天无活动后定时任务被暂停。

本地运行：

```sh
pip install -r requirements.txt
python build.py
python build.py --offline tests   # 用 tests/ 里的网页快照，不联网
```

订阅源只包含标题、摘要、作者和链接，正文请在原网站阅读。内容版权归各网站及原作者所有，本项目与这些网站无关。
