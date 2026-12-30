# 钢研侠Worker 需求说明书\-初稿

# 文档信息

## 版本记录

|版本|日期|修订人|修订说明|状态|
|---|---|---|---|---|
|V0\.1|2026\-12\-17|陈学文|初稿|待评审|

# 概述

## 定位

钢研侠Worker 是现有钢研侠的架构升级版，不是另起一个产品。同一个名字下，两代形态的分界很清楚：现有钢研侠回答完就结束，Worker 要把任务做完并交出文件。

Worker 基于 DeepSeek Harness 框架，属于"任务交付"型：自主思考、规划步骤，调用各种技能和工具执行任务，产出交付物。

## 现有钢研侠的问题

升级的出发点就是现有版本的四个短板。这四条同时是本次需求的由来，后面各章的功能都是要解决这几个问题。

|序号|现状|带来的问题|
|---|---|---|
|1|只是"问答型"，不是"任务交付"型|只会回答问题，不会调用工具生成交付物。答案拿到了，文件还得用户自己做|
|2|基于预编排的 dify 流程执行<br>|不是 agent 自主思考，能力边界在流程设计时就定死了。流程里没写的情况处理不了，每加一种任务都要改流程，扩展性差|
|3|无法支持用户的思路落地|用户无法自己创建 AI 能力，专家、技能、连接、GUI 应用四类都只能等平台方开发|
|4|没有共享渠道|优秀的 AI 能力传不出去，也装不进来。用得好的人只能自己在原地用|

## Worker 的升级点

四个短板对应四件事，逐项对照如下。

|维度|现有钢研侠|钢研侠Worker|
|---|---|---|
|执行方式|问答型，回答完即结束|任务交付型，调用各种技能和工具执行任务，产出交付物|
|执行引擎|预编排的 dify 流程|DeepSeek Harness 框架，自主思考与规划|
|能力扩展|无开放性，能力由平台方开发|用户可自建专家、技能、GUI应用、连接器四类 AI 能力；<br>后台管理员也可以随时扩展预置能力。|
|能力共享|无渠道|插件广场：自建能力可分享，也可安装他人分享的能力|

## 需求范围

钢研侠Worker 的核心需求范围分6块：

1. **保留现有钢研侠的核心功能**

知识库、笔记、写作、智能问数、会议纪要等原有功能迁移到新架构上，并做一些提升，比如：知识库内的问答升级为"任务交付"型，由自主agent执行任务，可输出交付物。

2. **新增功能**

定时任务：让 Worker 按设定的时间或周期自动执行一条任务，比如每天早晨汇总一次行业动态、每周固定时间出一份材料草稿；执行结果落在工作区里，用户回来直接取，不用每次都从头交代一遍。

3. **agent 通用能力**

理解与上下文、规划与拆解、工具与技能调用、记忆、反思与校验、执行与交付六块，这六块能力是 Worker 区别于预编排流程的底座，必须具备。

4. **预置核心能力，由管理后台逐步扩充**

- 脚本生成和执行

- 网络搜索

- txt、word、excel、ppt、pdf 文档的读取、展示、修改、生成与下载

- 生成网页并预览网页

- 生成简单的矢量图片

- 生成各种图表并渲染（例如：echarts、mermaid、xmind等）

- 公文写作

- 输出公文样式的 word

5. **插件管理**

通过插件机制来保持钢研侠worker功能的开放性：

- 插件的安装、卸载、更新；

- 用户自己创造插件（技能、专家、界面应用、连接器）

- 把自己创造的插件（技能、专家、界面应用、连接器）放到广场分享

- 从广场安装他人分享的插件

- 定向分享（指定人员分享，范围限制，比如不超过100人）

6. **首批插件广场上架的技能**

集团内部调研，筛选出需求最迫切的一批技能，将这些技能做成插件并放置在插件广场。清单见第6章。

## 名词说明

|名词|说明|
|---|---|
|钢研侠Worker|本需求描述的产品，现有钢研侠的架构升级版，下文简称 Worker|
|工作区|云端文件与会话的容器，用户在其下组织文件、发起会话|
|会话|一次任务的完整交互记录，归属于某个工作区|
|技能|Agent 可调用的一项能力，可在对话区指定，也可由 Worker 自行判断选用|
|专家、连接器、GUI 应用|与技能并列的三类插件对象，四类的边界见 5\.1|
|插件广场|用户分享与安装 AI 能力的场所：自建能力可上架分享，也可从广场安装他人分享的能力|
|DSH（DeepSeek Harness）|Worker 所基于的 agent 框架。DeepSeek Harness是深度求索（DeepSeek）公司推出并开源的一款[智能体](https://baike.baidu.com/item/%E6%99%BA%E8%83%BD%E4%BD%93/67988544?fromModule=lemma_inlink)（Agent）运行时框架，于2026年8月13日晚以MIT协议开源v0\.1开发者预览版，其核心设计理念为“一切皆插件”，基于Cordis插件系统构建。|

# 界面总体结构与运行方式

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZjRhZWIwMzU2YTA1YWUwZGM0MTYyMGUxMzgxYThhMjVfOWZiNThkOGFjZDY1NmEyNzQ5ZGYyNDg4OWIxMGZkYWRfSUQ6NzcyMTYwMDc4NjcyNzczNDQ1MF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

界面由**菜单区、工作区、会话区**组成。三者的数据关系：菜单区是各界面应用的统一入口；工作区对应云端主机的目录，会话记录以及任务执行中产生的文件落在该工作区内；会话区是用户与智能体的交互区域。

|区域|承载内容|关键要求|
|---|---|---|
|菜单区|插件管理、定时任务、笔记、知识库、写作、会议、智能问数，共 7 个入口|每个菜单都有自己对应的功能界面，数据权限、接口权限由后端自行控制。|
|工作区|用户文件、任务产生的文件、用户会话记录|不提供本地目录作为工作区，所有被操作的文件和执行的脚本都在云端目录|
|会话区|会话使用的模型、任务类型、资料、技能、权限五项配置，加对话过程与产物|五项配置在发起任务前可设，权限决定 Agent 能做什么；生成的文件可以预览和下载|

# 功能需求详情

## agent通用能力

理解与上下文感知、规划与拆解、工具与技能调用、记忆、反思与校验、执行与交付这六项能力，是 Worker 区别于预编排流程的核心底座。预编排流程按固定脚本运行，缺少动态适配能力；而 Worker 依托这六项能力，能够读懂任务背景、自主拆分目标、按需调用能力、沉淀上下文信息，在过程中持续校验调整，最终自主完成交付。这套能力组合赋予 Worker 灵活处理不确定任务的特质，也是其实现自主智能的关键基础。

|能力块|要求|
|---|---|
|理解与上下文|解析用户输入，判断任务类型和真实意图；加载指定资料、会话历史与工作区状态，形成可用上下文；信息不足时主动追问，不先猜着做|
|规划与拆解|把任务拆成可执行的步骤，明确先后与依赖；预先判断需要哪些工具、哪些资料、大概几步能完成；执行中按中间结果调整计划|
|工具与技能调用|按任务选择正确的工具或技能，不滥用也不遗漏；正确构造参数，处理返回结果的结构与异常；调用失败时能重试、换工具或换方案，并说明卡在哪|
|记忆|短期维持一条会话内的状态，多轮不丢；长期保存用户偏好、常用领域、写作风格等，跨会话可用；记忆可查看、可编辑、可删除|
|反思与校验|交付前自检产出是否满足要求，格式、口径、依据是否对得上；依据不足或结论冲突时重新检索或标注不确定；校验不通过时自行修正，不把问题留给用户|
|执行与交付|在受控环境内操作文件、运行代码、生成交付物并落盘；按权限边界行事，越界操作需确认或拒绝；全过程可追溯，记录每步做了什么|

## **预置核心能力**

预置核心能力是指钢研侠worker安装即具备的常用办公技能，这些技能无需单独安装，开箱即用。

后台管理员工可以随时优化和扩充预置核心能力。

### 生成脚本和执行脚本

代码生成与执行是钢研侠 Worker 的基础核心能力，使其能够自主应对各类未曾遇到的全新问题。钢研侠 Worker 收到任务后，会先判断是否存在现成技能或工具可直接调用，以此提升任务效率；若无适配能力，则自主编写脚本完成任务处理，相应地，整体执行耗时会更长。

### 网络搜索

支持实时联网检索公开互联网信息，获取最新政策、新闻、资料、数据等内容。可根据问题自动筛选、汇总多源信息，提炼要点并标注参考来源，弥补模型静态知识局限，满足调研查证、资讯收集、资料核验等场景需求。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YWQzZGI4YTJhZjBhODA4ZmFlOTg4MjMyNTMwZmZlNTRfMTRlYTk2M2YzMWZiMjkyOGY5OWFjMTE5OGI2YzQ2MzBfSUQ6NzcyMDU4MjMzMjE1Njc0Mjg4OV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### txt、word、excel、ppt、pdf 文档的读取、展示、修改、生成与下载

支持 txt、Word、Excel、PPT、PDF 等常见文档的一体化处理。可读取解析文档内容，在线预览展示文本、表格、版式信息；支持按需修改正文、表格、样式等内容，也能根据指令从零生成全新文档。处理完成后可直接导出文件下载，兼顾文本查阅、内容编辑、资料创作与文件导出需求，覆盖日常办公、材料整理、数据填报、演示制作等多种文档场景，无需切换多个工具，实现文档全流程高效处理。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NzMzODU0NTdiOWI3YjE1OTFkNDNmZGVkYzllMWNmZmVfMWY3MWI1Yzg5MTc2MDAyZWFmNDJiOTVjOGU0NjA4ODVfSUQ6NzcyMDU4MTY0NjY2MzUzNTkxMV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 生成网页并预览网页

根据描述自动生成网页代码，支持在线预览页面效果，快速制作简易展示页面、表单或演示页面。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NjJmOGEzOTg1YmM3YzIwNzRiZTA5ZTNkZDVhOTQ5MjlfMWU1ODU2YzM4M2M2NGFjMzg0MGQ1MjVhMGMzZTYxODNfSUQ6NzcyMDU3ODQ1OTM0NDU3MTM1OV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 生成简单的矢量图片

输出 SVG 等矢量图形，放大不失真，适合制作图标、示意图、标识类轻量化图形素材。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OWQ5MmQ5NGFhZTRhMWU5NWUzYTNiMDhiNGZmYzBjZDBfOGU4ZDBiNTA0YzEzY2Y0MTc1ODk3YTc5M2U3ZTk0ZWVfSUQ6NzcyMDU3NjQ5MTU0MTMzNTAxNF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 生成各种图表并渲染（例如：echarts、mermaid、xmind等）

支持根据数据来源（用户输入、文件、网络搜索等）生成统计图表、流程图、思维导图等可视化绘制，解析语法并渲染出图，直观呈现数据与逻辑关系。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZDJlN2M5MjQ4Yzc5MTdkM2EzYjYxZjBhYzBhZmZlZTFfOTUzNDBlMWRkMmNjZjg4YmM1NGY2MTg4MThhMmI5YTNfSUQ6NzcyMDU3Njk3MDkyOTA5ODAyMF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 公文写作

按公文规范撰写通知、报告、函件等文稿，把控行文措辞、结构逻辑，完成初稿起草、润色修改。

### 输出公文样式的 word

输出符合公文版式规范的 Word 文件，统一标题、段落、排版格式，直接满足公文成文交付要求。

## 菜单区

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ODEzM2VkNjVmZDM5YmU3M2ViNzhhNGI2ODZlMjEwYjRfZTA4Y2ZhM2UyYjRhNzAxNTlhZTNmMGYyMjQ2NWFjODVfSUQ6NzcyMTYwMTA4OTU2ODU5MDgwOV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 插件管理

具体功能见第5章\[插件管理\]

### 自动化任务

自动化任务模块按预设时间自动发起任务对话，适用于每日简报、定时巡检、周期汇总、到期提醒等场景。用户可用自然语言定义任务内容，设置执行时间、工作区及执行位置；模块支持任务的创建、查看、修改、暂停、恢复、立即执行和删除，并可查询运行记录。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YjE0N2IwOTI5MTRhY2VjZWIyYTg0NDI5NTgyZTlhNDZfMmVhYmY0NDMxN2ZjYjAyMjE1MzYxNzk2YTBjMWU1OGRfSUQ6NzcyMDU0ODgxMjcwODEzODE4OF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

- 自动创建任务

通过对话创建任务：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YmMzY2E1OTM5NTM5N2JlMzBkZTA2NDRjZmU3ZmQwMThfMzI1MDc2NTg3MTYzZmYzYzgzNTljNGFiZjQwOWVlNjNfSUQ6NzcyMDU1MDgwMjE3NTM4MDQyM18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

- 手动创建任务

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YTI0NGE4ZTdjZTNkNTI3NTE4YmI2MmUyOGM3ZjE0MThfYTVhMTU3MzAxNDcyZDM0ODExMmY1ODg2MTdmNWQ3ZjhfSUQ6NzcyMDU1MDMxMzM2NzExMzAxMF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

- 修改任务

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NzIyZWJhNjA3ZjBhMzhlNDNhYmQ5ZWQ4ZTZlYTdlNGZfODgxMmJlNWY0OGIzNjBlYTM0ZjlmOTBkY2Q5MjFmY2FfSUQ6NzcyMDU1MDU4NDQ5NjMyNzY2M18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

- 查看任务运行记录

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZWNlNTZmNzFiNjYyYmRjNTUzZDk3YTI3ODM1MDhmOWRfNzViMzJhMjliNTYyYjI0OGZjMjJiYzY0ODE5ZDZiMmFfSUQ6NzcyMDU2MzQwNzA2NTU2NjE4N18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 知识库

知识库的界面与原钢研侠的知识库模块的功能和界面一致，唯一改变的地方是：知识库内的问答不再保留独立的对话界面，找资料、问答、输出交付物等抽取成独立的技能，被agent调用。

### 笔记

笔记的界面与原钢研侠的笔记模块的功能和界面一致。

### 写作

写作的界面与原钢研侠的写作模块的功能和界面一致，唯一改变的地方是：写作里的“对话写作”不再保留独立的对话界面，找资料、写作、输出交付物等抽取成独立的技能，被agent调用。

### 智能问数

智能问数的界面与原钢研侠的智能问数模块的功能和界面一致。

### 会议纪要

会议纪要的界面与原钢研侠的会议纪要模块的功能和界面一致。

## 工作区

工作区对应**云端主机**的目录，会话记录以及任务执行中产生的文件落在该工作区内。

对工作区文件的操作不会影响用户本机，用户即使换了机器登录钢研侠worker加载的工作区和会话记录完全不变。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MGM4MzAzMzIxYjZiM2E0MmFhYmU1M2QwZjM1ZWJjNGVfYWY4YTdhYjNjYzUyOGYyMTIyZGE4Yjc5ZmNmOGYzYjNfSUQ6NzcyMTU4ODk1OTgxNzY5ODUzNl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 创建、重命名、归档、删除工作区

**创建工作区：**只需要绑定对应的云端主机目录即可，同一个目录只能与一个工作区绑定。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OWZjZWIzYjg3YmVjZTJhOTllZWFlNzQ4OGY5YjgxMjRfYmQxYTM4OThiMGMwNTE2Zjg2ODgxYTg1OGI5MzkzY2VfSUQ6NzcyMTU4OTIxNTE4MDY3MTk0OV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

重命名、归档、删除工作区：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OWM1ZGIxN2ZmZWIxYzAzY2U1YzY0YmYzMjI2YTI2OWFfNDNmZDEwZDBjNTQ5N2M2MDVlYjc5ZmM3NGI3NmMyOGVfSUQ6NzcyMjMwOTM1NjIyMTc5NTUwNl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

**重命名：**将该工作区重命名，工作区的名称不能重复。

**归档工作区：**将该工作区隐藏，不删除该工作区的任何会话和文件，可以取消归档再次展示。

**删除工作区：**将该工作区彻底删除，同时删除该工作区的所有会话和文件，工作区占用的存储空间将释放。

如果一个新工作区绑定已有工作区的子目录，那么会形成工作区的嵌套，这对于大型项目分层管理比较实用：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NGY2YzcwOGEzNzAxYjRiNGUyNjE0NDgxOTU0MjA0ZGJfMTRmOGY3ZGZkOGExZDcyYTM2MWQwNjY3Njc4NTVlN2VfSUQ6NzcyMjcwMzgzNDU5NDc0MTU0M18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 工作区下新增、重命名、归档、删除会话

新增会话：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZmQzYzk5M2RlYWRlYWFhMzZhOWU1ZTM1NmRkYmY0MDBfYmY1MzRmYjRhODdkZjRlZTRiMmFhMTMwNmY5ZTlmMWVfSUQ6NzcyMTU4OTU2OTczNzU5MjA2M18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

重命名、归档、删除会话：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YmQ3OTdkNWUzNGEwY2IzZTY3NmYxY2NmNTQ0M2FhZDNfYmQwNjBmZTQ5NDY0ZmI5NDNhMTk3Y2Q5MWU2NDA3ZThfSUQ6NzcyMjMxMjIwMDMzNzM0NTgxMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

**重命名：**将该会话重命名。

**归档会话：**将该会话隐藏，不删除任何文件，可以取消归档再次展示。

**删除会话：**将该会话彻底删除，该会话所占用的存储空间将释放。

### 浏览工作区文件列表

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OTk3MWY1ZDA0OTFiNjJmMTg5NGJlNTgwYWIxNGFmOGNfYjU5OGQxZDZmMjJjMWI0OGE2YTQ3Y2U5ZjM4YTIyNDhfSUQ6NzcyMjcwMTA2OTg0Mjk1OTMwN18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)



![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MDEyZTcwNzdiNTc5YTUwYTQ5ZTQ2MzYxMjJiZTQ1MTZfMGE2ODI5Mzc3Njc1NDczZGY0MDRiYWQ0MTc0ZGZiMjRfSUQ6NzcyMjMxNjA0MzYxOTk3ODQ4OV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 预览文件

点击文件列表中的文件，可以预览文件：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ODQzNDc3NjFmZDNjZmY0ODA3ZmRkMmI1YWFlZDY4MmNfOGViZGQyM2I3ODhhOGNiNDk3MTRkZDJjZGU5ZWE1NzBfSUQ6NzcyMTU5MDQ1MDIyOTk4ODU4MV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 上传文件、删除文件、下载文件

支持往工作区上传文件和文件夹。

支持文件和文件夹的删除和下载。

工作区内的文件或文件夹可以添加到对话作为上下文。

### 工作区容量管理（二期实现）

由于用户的工作区对应云端主机的目录，必须限制每个用户的工作空间容量。

设定每个用户的初始容量，用户在界面上可以看到当前自己的总容量和已用容量。

用户可以申请扩容，管理员审批通过后即可生效。

## 会话区

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MTk5OWZjZGU2YTc0YjA0ZjRjNTc3M2ZmMGI5NzQ1OWZfNTZiNDU0MDQ3Y2MzZjRkMTU5MTgyNzgwODI3ZTM5YjVfSUQ6NzcyMTY5MjQ1Mjk4MTg1MzE0Nl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 对话区

对话区初始界面示意图：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=N2ZjYzM1Zjc0NGRhMDU0YWE4NmVmMjExMzdlZmM1ODdfYmU2YzMxYTUzMzE3YTJlZmYwOTQyMzcyOWIzYmM2MWJfSUQ6NzcyMTY4NTcxMTU2MTQ2MDcxNl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

#### /调指令或技能

在对话框中输入“/”，弹出“指令”或“技能”。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NWNhNjM4OWU5MDhiMWU3YWYxYzI5ODNkNjkzZDQzZjBfOGU3YTI5YzE2MThjZDM2NGVkMDY1OWY5MmU0MDNhNzRfSUQ6NzcyMTY4NTg1ODEwNTg4NzcxMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

其中：

**文件：**可以上传本地文件作为参考资料。

**目标：**设置一个长期的任务目标，这样任务将长期执行直到实现目标。

**反馈：**对当前会话的效果进行反馈，会将整个会话信息提交到后台，以便管理员分析问题。

**技能：**可选择当前已具备的技能来执行任务。

#### \+调指令

在对话框中点击“\+”，弹出“指令”。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZWU2ODU0NmU0NjUxM2JlYTMzNTZjNWNjZmIyYTkyY2RfNzc4ZWNmMjhjMTllZTZiZjdlZmU4OTgyZTMyNWIyMTZfSUQ6NzcyMTY4NTk3ODQ2OTE3NDQ4OV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

#### @指定资料

在对话框中输入“@”，弹出对话框，在对话框中可以选择以下资料作为上下文：

- **工作空间内的文件或文件夹**

- **知识库、知识库目录、知识库文件**

- **笔记**

- **历史会话**

#### 设置运行权限

可以选择任务执行时的权限。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NjQyZTU1OWEzZmI5ZTI1NDFhOGUxYjNkZmE0Mzc4NjVfZTAyNzFkYmIzNjBkY2RmYzQyMDYxNTY4ZjUxNWVkMzFfSUQ6NzcyMTY4OTM1NDg2MzY0MzYyMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

其中：

- 工作区内修改：所有操作都会在当前工作空间安全沙箱约束内进行，超出范围会请求你的允许。

- 完全权限：减少确认步骤，允许AI直接执行更多操作，可能涉及敏感操作、关键文件修改。

#### 选择专家（二期实现）

可以选择合适的专家来执行任务：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MGI4ODI2Y2E0ODhhNTYwNWZlNTQxYzZiOTk3OTk4YjNfNjIzOTc4MWM4YmM5OGE0Mzg5YjljMjFmN2IzMjY1YzRfSUQ6NzcyMTY5MDY5NzkyNTY0MzIzMV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

#### 选择大模型

可以选择合适的大模型来执行任务：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OGMyMTc5NmFhNDAwZDQ0MDg4ZWM2NTI0Zjg3NzNlOGZfNTJjNTBhM2QyZDZlYmYxZmY0Y2ZlYTJkZWUxMDY1OThfSUQ6NzcyMTY5MDk0ODA5MDYxMjcxMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

#### 语音输入

对话区域可以语音输入，只需点击“语音输入”按钮：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZTI3N2Q4MGVjNmFmYmUzYmYyNjY2NjU2MmNmZTc0YjZfMWIzN2FhN2Q4NjI0OGIyZjc2OWExMjg4MDA3YzFkNzVfSUQ6NzcyMTY5MTM3NjgyMDM5MTEzOF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

#### 回答效果反馈

可以对某一轮对话进行效果反馈，会将这一轮对话信息提交到后台，以便管理员分析问题。

### 文件浏览区

文件浏览区可以展示对话中生成的文件或者对话中引用的文件。

文件浏览器支持拖动调整宽度。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MDAyYjliZjNmOTlhZDE5YzA2YWE2YzM1ZGRhNTU4M2VfN2M4Y2FkNzRlNTM2YmFhNzYzNmZjNDAzZjU5OTgwYTdfSUQ6NzcyMTY5Mjc2MjA2ODc0OTI1MF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

# 插件管理

插件是按需加装的扩展包，用来给 worker增加新功能，是钢研侠worker保持开放性的关键机制。工具、界面、技能等都可以做成插件。在插件管理里安装后即可保存启用，对所有会话生效；每项插件都能单独开关、调整设置或卸载，界面改动即时可见，随时可以停用并恢复原样。

通过左侧的“插件管理”菜单进入插件管理界面。

## 插件的分类

|类型|定义|入口与主要交互|典型组成|示例|
|---|---|---|---|---|
|技能|围绕一个具体任务的可复用能力包，把完成方法、知识、工具调用或脚本封装起来，供助手、专家或应用按需调用。它不拥有独立角色身份，也没有独立工作台|通常不单独占用入口；由助手、专家或应用调用，或由用户显式触发；用户主要提出任务并查看结果|流程指令、知识资料、工具或脚本、简单参数|周报生成、会议纪要整理、表格清洗规则|
|界面应用|把一类工作流程做成独立、可操作界面的插件，拥有自己的入口、页面、状态和交互控件|用户打开独立页面或面板，通过表单、看板、编辑器等完成操作；AI 在后台辅助|页面与组件、数据与状态、设置、权限、可调用的 AI 能力|表格清洗工作台、知识库巡检看板、合同对比编辑器、修改润色编辑器|
|专家（二期实现）<br>|围绕一个领域或岗位设置的角色化智能体，拥有稳定身份、职责边界、工作方法和交付标准，能独立承接、推进一类任务并交付结果|用户先选择专家，再通过对话或委托任务来使用；平台提供统一的对话入口，可连续多轮<br>|角色设定、工作方法、知识范围、可调用的技能与工具、交付标准|招聘面试专家、代码评审专家、财务分析专家<br>|
|连接器（二期实现）|把外部应用、服务或数据源接入平台的桥接组件，通过授权认证与协议适配，向助手、专家或界面应用开放数据读写与操作能力。它不提供面向用户的独立工作台，也不承担任务编排职责|在连接器管理页或插件市场完成安装、授权与权限配置；一般不单独占用对话入口，由助手、专家或界面应用按需调用；用户主要在首次授权、调整权限范围或重新连接时介入，也可在任务中指定使用哪个连接器|服务地址与接口协议、认证授权凭据（OAuth / API Key）、权限范围与数据隔离策略、可调用的工具与动作清单、参数映射与异常处理|飞书连接器、微信连接器、腾讯文档连接器、企业微信连接器、GitHub 连接器、Jira 连接器、邮箱连接器、数据库连接器|

## 插件管理主界面原型

分3个tab页，插件广场、已安装、我的插件：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YWQ4ODg0NDJlM2IyYjBmMmU0ZWZjMjIzYjAwNGZiNTFfMzFlODEzNjAwZDhjMjAwOWZmMjBhOGZiNjk5ZGJlNTZfSUQ6NzcyMjMzODg5OTMxMzU0NDQzMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

## 插件广场（用户端）

可以搜索、安装、更新、卸载各类插件。

### 技能插件

可以对租户级和平台级的**技能插件**进行搜索、安装、更新、卸载操作。

### 界面应用

可以对租户级和平台级的**界面应用插**件进行搜索、安装、更新、卸载操作。

### 专家（二期实现）

可以对租户级和平台级的**专家插件**进行搜索、安装、更新、卸载操作。

### 连接器（二期实现）

可以对租户级和平台级的**连接器插件**进行搜索、安装、更新、卸载操作。

## 插件广场（管理端）（二期实现）

插件广场分为租户级和平台级。

租户是**钢研侠ai应用平台**中的一个概念，这个平台上可以有多个租户，每个租户可以创建多个应用。

钢研侠worker的定位是“集团”这个租户开发的一个具体应用。



**租户管理员**对租户级插件广场进行管理，包括以下内容：

1. 维护应用的核心能力插件，这些插件无需安装，开箱即用；

2. 开发优秀插件，上架到租户级插件广场，可按多种方式控制权限（组织单位、角色、个人定向）；

3. 审核用户提交的优秀插件，上架到租户级插件广场，可按多种方式控制权限（组织、角色、个人定向）；

4. 将优秀的插件推荐到平台级插件广场。



**平台管理员**对平台级插件广场进行管理，包括以下内容：

1. 开发优秀插件，上架到平台级插件广场，可按多种方式控制权限（租户、组织单位、角色、个人定向）；

2. 审核用户提交的优秀插件，上架到平台级插件广场，可按多种方式控制权限（租户、组织单位、角色、个人定向）；

3. 审核租户管理员推荐的优秀插件并上架到平台级插件广场，可按多种方式控制权限（租户、组织单位、角色、个人定向）。

## 已安装

可以查看各类已安装的插件，也可以对这些插件进行更新、卸载、启用/禁用操作。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NTQxNjVjYzc0Y2VjNTY0ODZjZTJmZGMzMjk1OTRjNDJfYzk0MWJhMjhlMzE5NmVkYjViMjdjMjkyY2U3ZjBkZjJfSUQ6NzcyMjM0MjE1NTEwODY5OTA4NV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

## 我的插件

### 我创建的

用户可以创建自己的插件包括技能、界面应用、专家（二期实现）、连接器（二期实现）。

可以查看用户自己创建的插件，包括技能、界面应用、专家、连接器。

可以对这些插件进行安装、更新、卸载操作。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=MWI0YTk5Zjg1ZGFmYzU4NTk0Zjc2YTE5ODBmZDQ0NzJfZTcyM2ViZTY4NTZkN2Y3MjA4YWM3MTFhMWE2OTk1ZTZfSUQ6NzcyMjM4NjA5NDQ2NTk0NDU1MV8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

点击“创建技能”按钮，可以弹出创建技能对话框，通过对话的方式逐步创建和完善自己的技能插件：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=NGQ1OTU3NzhmNjg2OWVkMWUxYmFjNTM1YWJhOTE4OTNfYmJmZWM5ZDdlMzhmNTI1NzY5ZjNlNDEwMDM1Nzg3ZThfSUQ6NzcyMjM4NjI2NTY0MzYxNzUwNF8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

点击“创建界面应用”按钮，可以弹出创建界面应用对话框，通过对话的方式逐步创建和完善自己的界面应用插件：

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZDY3ZWM0ZWUwZjY5NjYwYzVhMTlmZWU5M2RjMWYzMWRfZGY0Mzc3MGMxOGQyNDgwMzc4MmNlYmI1ZjBlYzYzNGJfSUQ6NzcyMjM4NjU2MjE5Mjc3MjAzM18xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

### 我分享的（二期实现）

用户可提交分享申请单，将本人创建的插件分享至租户级插件广场；经租户管理员审核通过后，该租户内用户即可在租户级插件广场搜索并安装该插件。

租户管理员亦可申请将该插件分享至平台级插件广场；经平台管理员审核通过后，全平台用户均可在平台级插件广场搜索并安装该插件。

用户可以查看自己的分享申请单，查看审批状态，修改申请单信息。

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=N2Q0ZGMwNmZjN2RjMzc3MmI0OTM0OGNmZmIyYjRhYWRfNTIyZDIyNWVhNTdiYmM3ZmRiZTcxNjVkOTFjMzhhNzdfSUQ6NzcyMDQ4ODY4NzE5MjcyMjczMl8xNzk4NTUwMDU2OjE3OTg2MzY0NTZfVjM)

## 插件的升级

### 分享新版本（二期实现）

对已分享至租户级插件广场的插件，用户优化并生成新版本后，可再次提交分享申请单，申请分享该新版本；经租户管理员审核通过后，新版本将替换租户级插件广场中已上架的旧版本。

### 获取新版本

租户管理员和平台管理员可以更新插件广场里插件的版本，用户如果安装了旧版本的插件，可以一键更新成新版本。

# 首批插件广场技能

下列技能以“技能插件”形式在租户级插件广场提供，租户内用户可根据需要自行安装和卸载。

1. **套PPT模板：**以样例pptx为母版逐页原位改写文字、表格与图表，保留母版、配色、页码与占位符;也支持快速改版汇报材料。

2. **智能生成图表或看板：**按结果数据形态\(维度数、度量数、是否时间序列、基数\)与问题意图自动选择图表类型并生成图表配置，支持自然语言改写图表，并把多个分析结果组装为看板。

3. **中文长文档撰写：**手册、培训材料、汇报材料、方案等先出大纲，再分批写、分批审。

4. **改稿核对：**对照原文核对去痕改写稿，逐项检查新增、丢失、确定性变化、归因与限定完整性，输出通过/待补正/不通过三档核对报告。

5. **深度研究：**多源深度研究代理，搜索网页并综合发现，交付带引用的报告。

6. **多格式文档内容摘要：**多格式内容摘要\(网页/PDF/图片/音频\)。

7. **一页纸摘要：**把长报告、方案、调研或纪要浓缩成一页纸:结论前置，再讲背景、核心论据、行动建议与风险提示，控制在一页A4或单页PPT体量。

8. **xmind生成器：**根据文件内容或文本描述生成XMind思维导图文件\(\.xmind\)。

9. **纪要汇总提炼：**从录音转文字、图片/截图、会议纪要、零散笔记、聊天记录等多种输入中汇总提炼工作事项。

10. **生成SOP流程文档：**把散在脑子里的流程写成完整SOP:流程图、RACI责任矩阵、分步操作说明，以及例外情况与边界处理。适合交接、审计、新人培训等需要固化流程时。

# 其他需求

## IAM统一登陆

钢研侠worker通过IAM统一登录，worker中访问应用系统后台时统一使用IAM的token。

## 人设和记忆

worker需支持人设和跨会话事实记忆。

### 人设

人设模块是智能体的行为控制系统，直接决定其交互语气、行事风格、边界约束与内容输出偏好。

1. 支持两种人设构建模式：一是支持人工手动录入与精细化编辑，实现人设的精准定义；二是通过实时监听全量对话流，从历史交互数据中自动提炼用户/角色的语言风格与行为约束，动态更新人设画像。

2. 在智能体发起请求的阶段，系统将自动把校准后的人设参数注入系统提示词，确保每一次响应都严格对齐预设的行为规范。

### **跨会话事实记忆**

系统需具备跨会话的长期记忆能力，能够精准提取并持久化存储用户历史对话中的关键事实信息。例如，当用户在过往会话中提及“回老家单程高速里程为300公里”时，若在新会话中咨询“电车续航选购建议”，系统应自动关联该历史数据，提供更具针对性的续航推荐，从而实现连贯且个性化的智能交互。

## 支持agent自动推荐插件

woker在执行任务时，如果需要用到一些特殊技能，但是用户又没有安装的，可以弹出提示询问用户是否安装。

## 知识库开关

当用户没有明确指定哪个知识库，可以使用知识库开关。如果开着，则表示优先全库搜索知识库；如果关着，则表示明确不搜索知识库。

## worker升级

worker升级有3种场景：

1. 用户登出了worker，下次再登入自动加载最新版本，用户完全无感知。

2. 用户正在使用worker，如果有新版本，会弹出升级提示框，用户可以自行选择是否升级，如果用户本次不升级，也可以后续随时手动触发升级。

3. 用登入了worker，但是长时间没有使用，worker处于休眠状态，如果有新版本，会提示有新版本，用户可以自行选择是否升级。



