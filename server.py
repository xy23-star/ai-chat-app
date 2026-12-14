# -*- coding: utf-8 -*-
"""
实时流式 AI 聊天系统 (A1)
后端：FastAPI + WebSocket
功能：
  1. 打开会话，AI 主动先开口
  2. 用户输入后，AI 逐字流式回复
  3. 用户可中途打断，旧回复停止，结合新输入继续
  4. 维护完整对话上下文，记录打断位置
  5. 用户长时间不输入，AI 主动询问"你还在吗"
运行：python server.py，浏览器打开 http://localhost:8000
"""

import os
import json
import time
import asyncio
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from openai import OpenAI

# ============ 配置区（只改这里） ============
# 用 DeepSeek：base_url 保持下面这个，填你的 DeepSeek API Key
# 想换豆包(火山方舟)：base_url 改成 https://ark.cn-beijing.volces.com/api/v3
#                   model 填你的接入点ID(ep-xxxx)，API Key 填火山方舟的钥匙
# ★★★ 把下面引号里换成你自己的 sk- 开头密钥（考完上传 GitHub 前要删掉！）★★★
API_KEY = os.getenv("LLM_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

# 发呆多少秒后 AI 主动搭话
IDLE_SECONDS = 30
# ============================================

app = FastAPI()

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

# 每个会话的状态
sessions = {}


def now_str():
    return datetime.now().strftime("%H:%M:%S")


@app.get("/")
async def index():
    with open("index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    await websocket.accept()

    # 会话状态
    state = {
        "history": [],          # 完整对话上下文
        "current_task": None,   # 当前正在流式生成的任务
        "idle_timer": None,     # 发呆定时器
        "interrupted_at": None, # 记录打断位置
    }
    sessions[id(websocket)] = state

    # 系统人设：像打电话一样自然、简短、会主动搭话
    system_prompt = {
        "role": "system",
        "content": (
            "你是一个像电话通话一样自然的聊天伙伴。"
            "回复要简短口语化，每次一两句话。"
            "用户说话时你要及时回应；如果用户中途打断你，"
            "你要结合他刚说的话继续聊，不要重复已经说过的内容。"
        ),
    }

    async def stop_current():
        if state["current_task"] is not None:
            state["current_task"].cancel()
            try:
                await state["current_task"]
            except (asyncio.CancelledError, Exception):
                pass
            state["current_task"] = None

    async def cancel_idle():
        if state["idle_timer"] is not None:
            state["idle_timer"].cancel()
            state["idle_timer"] = None

    async def idle_warning():
        await asyncio.sleep(IDLE_SECONDS)
        # 超时后主动问一句
        await websocket.send_json({
            "type": "ai_stream",
            "content": "（AI 主动）你还在吗？我在听，你可以继续说。",
            "ts": now_str(),
            "idle": True,
        })
        await websocket.send_json({"type": "done"})

    def reset_idle():
        asyncio.create_task(cancel_idle())
        state["idle_timer"] = asyncio.create_task(idle_warning())

    async def stream_reply(messages, tag="reply"):
        """调用大模型并逐字推送给前端"""
        await websocket.send_json({"type": "thinking"})
        full = ""
        cancelled = False
        try:
            # 用异步方式调用，这样被 cancel 时能立刻停止
            stream = await asyncio.to_thread(
                client.chat.completions.create,
                model=MODEL,
                messages=messages,
                stream=True,
            )
            for chunk in stream:
                # 每收一个分片都检查是否被取消
                if asyncio.current_task().cancelled():
                    cancelled = True
                    break
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    full += delta
                    await websocket.send_json({
                        "type": "ai_stream",
                        "content": delta,
                        "ts": now_str(),
                        "tag": tag,
                    })
            if cancelled:
                raise asyncio.CancelledError()
            # 结束
            state["history"].append({"role": "assistant", "content": full})
            await websocket.send_json({"type": "done", "full": full})
        except asyncio.CancelledError:
            # 被打断：保留已生成内容，记录打断
            state["interrupted_at"] = full
            state["history"].append({"role": "assistant", "content": full + "（被用户打断）"})
            await websocket.send_json({"type": "interrupted", "partial": full})
            raise
        except Exception as e:
            await websocket.send_json({"type": "error", "msg": str(e)})

    # 连接后 AI 主动先开口
    async def greet():
        await websocket.send_json({"type": "thinking"})
        try:
            stream = client.chat.completions.create(
                model=MODEL,
                messages=[system_prompt, {"role": "user", "content": "请你先主动打个招呼，开启一段轻松的对话。"}],
                stream=True,
            )
            full = ""
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    full += delta
                    await websocket.send_json({
                        "type": "ai_stream", "content": delta, "ts": now_str(), "tag": "greet",
                    })
            state["history"].append({"role": "assistant", "content": full})
            await websocket.send_json({"type": "done", "full": full})
        except Exception as e:
            await websocket.send_json({"type": "error", "msg": str(e)})

    # 先打招呼
    asyncio.create_task(greet())
    reset_idle()

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "user_message":
                # 用户发消息：先打断正在说的
                await stop_current()
                await cancel_idle()

                user_text = data["content"]
                state["history"].append({"role": "user", "content": user_text})

                # 如果之前被打断过，把打断信息也带给模型
                messages = [system_prompt] + state["history"]
                if state["interrupted_at"]:
                    messages.append({
                        "role": "system",
                        "content": f"刚才你说到一半被打断，已说到：{state['interrupted_at']}。"
                                   "请结合用户新说的话自然继续，不要重复已说内容。",
                    })
                    state["interrupted_at"] = None

                task = asyncio.create_task(stream_reply(messages))
                state["current_task"] = task
                reset_idle()

            elif msg_type == "interrupt":
                # 用户主动打断
                await stop_current()
                await cancel_idle()

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        pass
    finally:
        await stop_current()
        await cancel_idle()
        sessions.pop(id(websocket), None)


if __name__ == "__main__":
    # 兼容：若系统 site-packages 里缺 websockets，从临时依赖目录加载
    import sys, os, tempfile
    _libdir = os.path.join(tempfile.gettempdir(), "pylibs")
    if os.path.isdir(_libdir) and _libdir not in sys.path:
        sys.path.insert(0, _libdir)
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
