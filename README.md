# 实时流式 AI 聊天系统（A1）

基于 WebSocket 的实时流式 AI 对话应用，模拟"文字电话"：AI 主动开口、逐字流式回复、用户可中途打断、长时间不输入 AI 主动搭话。

## 功能对照（原题要求）

| 原题要求 | 本项目实现 |
|---|---|
| 打开会话 AI 先主动发起 | 连接后 AI 自动打招呼 |
| 用户输入后 AI 逐步流式显示回复 | WebSocket 逐字推送（ai_stream） |
| 用户可在回复过程中插话打断 | 「打断」按钮 / 发送即打断，旧回复停止 |
| 结合已有对话、打断位置生成后续回复 | 维护完整 history，把已说到的部分带给模型 |
| 保存完整会话上下文 | 服务端 history 数组全程保留 |
| 长时间无输入主动询问 | 30 秒无输入自动发"你还在吗" |
| 聊天区 / 输入框 / 发送按钮 / 流式显示 / 滚动历史 / 输入状态 / 时间戳 / 深色模式 / 多会话标签 | 全部实现 |

## 环境要求
- Windows 11 / Python 3.9+
- DeepSeek API Key（https://platform.deepseek.com 注册获取）

## 运行方法

1. 安装依赖：
```
pip install -r requirements.txt
```

2. 设置环境变量（二选一）：

   方式一：命令行临时设置（每次运行前执行）
```
set LLM_API_KEY=你的DeepSeek密钥
set LLM_BASE_URL=https://api.deepseek.com
set LLM_MODEL=deepseek-chat
python server.py
```

   方式二：直接改 server.py 顶部配置区的 API_KEY。

3. 浏览器打开：http://localhost:8000

## 操作说明
- 打开页面，AI 先打招呼并逐字输出。
- 输入消息回车发送，AI 逐字回复。
- AI 正在说时，点「打断」或直接发新消息，旧回复立即停止，AI 结合新话继续。
- 30 秒不说话，AI 主动问"你还在吗"。
- 右上角可切换深色模式、新建会话标签。

## 架构
浏览器(前端 index.html)  ←→  WebSocket(/ws)  ←→  FastAPI 后端(server.py)  ←→  DeepSeek 流式 API

```
┌──────────┐  WebSocket   ┌──────────────┐  流式请求   ┌──────────┐
│ 浏览器前端 │ ◄──────────► │ FastAPI 后端  │ ◄────────► │ DeepSeek  │
│ 聊天界面   │  ai_stream   │ 上下文/打断/  │  stream=true│   API    │
│ 深色/多标签│              │ 发呆检测      │            │          │
└──────────┘              └──────────────┘            └──────────┘
```

## 运行演示
![演示动图](demo.gif)

## AI 辅助交流记录
（此处放 3 张与 AI 交流的真实截图）
