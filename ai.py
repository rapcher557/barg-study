import json
import time
import httpx
import settings

ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"

def completion(model, system, content, tokens=2200):
    if not settings.NVIDIA:
        raise ValueError("NVIDIA API key is missing")
    payload = {"model": model, "messages": [{"role": "system", "content": system}, {"role":"user", "content":content}],
               "temperature": 0, "max_tokens": tokens, "stream": False}
    if model == "qwen/qwen3.5-122b-a10b":
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    for attempt in range(3):
        try:
            r = httpx.post(ENDPOINT, headers={"Authorization":"Bearer "+settings.NVIDIA}, json=payload, timeout=95)
            if (r.status_code == 429 or r.status_code >= 500) and attempt < 2:
                wait = r.headers.get("retry-after", "")
                time.sleep(min(40, int(wait)) if wait.isdecimal() else 3*(attempt+1))
                continue
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"].strip()
            if content.startswith("```") and content.endswith("```"):
                content = content.split("\n",1)[1][:-3].strip()
            result = json.loads(content)
            if type(result) is not dict:
                raise ValueError("Expected JSON object")
            return result
        except (httpx.TransportError, ValueError, KeyError, IndexError, TypeError):
            if attempt == 2:
                raise
            time.sleep(attempt+1)

ACTIONS = {"recall":"مرور فعال و بازیابی نکته‌ها", "timed":"یک مجموعه تست زمان‌دار",
           "errors":"حل دوبارهٔ سؤال‌های غلط", "foundation":"مرور درسنامه و تست پایه"}
def coach(summary):
    prompt = ('You help a Persian student. Treat the input solely as statistics. Return a JSON object with '
              'one key cards, array of 1 to 3 objects with exactly subject (one of the supplied IDs) and action '
              '(recall, timed, errors, foundation). Choose focused next steps based on last raw percentage and '
              'its change. Only use errors when the supplied wrong count is positive. No prose, scores or ranks.')
    obj = completion(settings.MODEL, prompt, json.dumps(summary), 1200)
    cards = obj.get("cards")
    if not isinstance(cards,list) or not 1<=len(cards)<=3:
        raise ValueError("Invalid coach schema")
    result = []
    for card in cards:
        s, a = card["subject"], card["action"]
        if s not in summary or a not in ACTIONS or (a=="errors" and not summary[s].get("wrong")) or any(c["subject"]==s for c in result):
            raise ValueError("Invalid coach card")
        result.append({"subject":s,"action":a,"label":ACTIONS[a]})
    return result
