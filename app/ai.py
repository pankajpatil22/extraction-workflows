import json
import httpx
from .config import settings

class Provider:
    def generate(self, system, prompt, schema, facts=None):
        if settings.ai_provider == "mock":
            if facts is None:
                raise ValueError("Mock provider does not fabricate extracted facts; use rule extraction")
            claims = [{"text": f"{label}: {f['value']}", "fact_ids": f["fact_ids"]} for label, f in facts.items()]
            output={"narrative": "Synthetic demonstration draft. " + "; ".join(c["text"] for c in claims), "claims": claims, "draft": True}
            for key in ['missing_data','qa_flags']:
                if key in schema.get('properties',{}):output[key]=[] if key=='missing_data' else ['Mock provider: synthetic demonstration, not live GPT']
            return output, {}
        if not settings.ai_api_key:
            raise ValueError("AI provider credentials are missing")
        headers = {"Content-Type": "application/json"}
        if settings.ai_provider == "azure":
            url = f"{settings.ai_base_url.rstrip('/')}/openai/deployments/{settings.ai_model}/chat/completions"
            params = {"api-version": settings.azure_api_version}
            headers["api-key"] = settings.ai_api_key
        elif settings.ai_provider == "openai":
            url = settings.ai_base_url.rstrip('/') + "/chat/completions"
            params = {}
            headers["Authorization"] = "Bearer " + settings.ai_api_key
        else:
            raise ValueError("Unsupported AI provider")
        response = httpx.post(url, params=params, headers=headers, json={"model": settings.ai_model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}], "response_format": {"type": "json_schema", "json_schema": {"name": "output", "schema": schema, "strict": True}}}, timeout=90)
        # Avoid including provider response bodies or secrets in exceptions/history.
        if response.status_code >= 400:
            raise ValueError(f"AI provider returned HTTP {response.status_code}")
        body = response.json()
        return json.loads(body["choices"][0]["message"]["content"]), body.get("usage", {})

provider = Provider()
