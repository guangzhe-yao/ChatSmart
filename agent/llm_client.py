# -*- coding: utf-8 -*-
"""
llm_client.py - 云端模型 Provider 适配层

当前支持：
- zhipu：智谱 GLM，使用 zhipuai SDK
- mimo：小米 MiMo Token Plan，使用 OpenAI-compatible HTTP 接口

对外暴露与 zhipuai 类似的 client.chat.completions.create(...) 形状，
让 Dialogue / Vision / Memory 不关心底层 Provider。
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
import time
import requests

import config


@dataclass
class LLMResponse:
    content: str
    raw: dict | None = None

    @property
    def choices(self):
        message = SimpleNamespace(content=self.content)
        return [SimpleNamespace(message=message)]


class MimoCompletions:
    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def create(self, **kwargs):
        if not self.api_key:
            raise RuntimeError("MIMO_API_KEY 未设置，无法调用 MiMo API")

        payload = dict(kwargs)
        # MiMo 会返回 reasoning_content，小 max_tokens 容易把预算耗在推理上导致 content 截断。
        payload["max_tokens"] = max(
            int(payload.get("max_tokens") or 0),
            config.MIMO_MIN_MAX_TOKENS,
        )
        if config.MIMO_DISABLE_THINKING:
            payload.setdefault("enable_thinking", False)
            payload.setdefault("reasoning", {"enabled": False, "exclude": True})

        resp = self._post_with_retry(payload)
        if resp.status_code == 400 and self._looks_like_extra_param_error(resp.text):
            payload.pop("enable_thinking", None)
            payload.pop("reasoning", None)
            resp = self._post_with_retry(payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"MiMo API 调用失败 {resp.status_code}: {resp.text[:500]}")

        data = resp.json()
        message = data["choices"][0]["message"]
        content = (message.get("content") or "").strip()
        if not content:
            retry_payload = dict(payload)
            retry_payload["max_tokens"] = max(
                int(retry_payload.get("max_tokens") or 0),
                config.MIMO_EMPTY_RETRY_TOKENS,
            )
            resp = self._post_with_retry(retry_payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"MiMo API 空正文重试失败 {resp.status_code}: {resp.text[:500]}")
            data = resp.json()
            message = data["choices"][0]["message"]
            content = (message.get("content") or "").strip()
        if not content:
            raise RuntimeError("MiMo API 返回空正文，可能是 max_tokens 被 reasoning_content 消耗")
        return LLMResponse(content=content, raw=data)

    @staticmethod
    def _looks_like_extra_param_error(text: str) -> bool:
        lowered = (text or "").lower()
        return (
            "enable_thinking" in lowered
            or "reasoning" in lowered and ("unknown" in lowered or "invalid" in lowered)
            or "extra" in lowered and "forbid" in lowered
        )

    def _post_with_retry(self, payload: dict):
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_error = None
        for attempt in range(config.MIMO_MAX_RETRY):
            try:
                resp = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=config.MIMO_TIMEOUT,
                )
                if resp.status_code not in (408, 409, 429) and resp.status_code < 500:
                    return resp
                last_error = RuntimeError(
                    f"MiMo API 暂时不可用 {resp.status_code}: {resp.text[:300]}"
                )
            except requests.RequestException as e:
                last_error = e

            if attempt < config.MIMO_MAX_RETRY - 1:
                wait = min(1.5 * (attempt + 1), 4.0)
                print(f"[LLM] MiMo 调用失败，{wait:.1f}s 后重试({attempt+1}/{config.MIMO_MAX_RETRY}): {last_error}")
                time.sleep(wait)

        raise RuntimeError(f"MiMo API 重试失败: {last_error}")


class MimoClient:
    def __init__(self, api_key: str, base_url: str):
        self.chat = SimpleNamespace(
            completions=MimoCompletions(api_key=api_key, base_url=base_url)
        )


def create_llm_client():
    provider = config.LLM_PROVIDER
    if provider == "mimo":
        print(f"[LLM] 使用 MiMo API: text={config.TEXT_MODEL}, vision={config.VISION_MODEL}")
        return MimoClient(api_key=config.MIMO_API_KEY, base_url=config.MIMO_BASE_URL)
    if provider == "zhipu":
        from zhipuai import ZhipuAI

        print(f"[LLM] 使用 ZhipuAI: text={config.TEXT_MODEL}, vision={config.VISION_MODEL}")
        return ZhipuAI(api_key=config.API_KEY)
    raise ValueError(f"未知 LLM_PROVIDER: {provider}")
