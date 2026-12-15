"""Run HEBATRON (a Hebrew language model) on this computer with llama.cpp, for jobs done ahead of time.

The model is 18 GB: llama.cpp keeps what it can on the GPU and the rest in memory (--fit). Nothing is sent
anywhere; the server only listens on this computer and is stopped when the job ends.

    with LocalLLM() as llm:
        answer = llm.json(messages, schema)
"""
import json
import os
import subprocess
import time

import requests

LLM_DIR = os.path.join(os.path.expanduser("~"), ".cache", "lecture-search", "llm")
SERVER = os.path.join(LLM_DIR, "llama.cpp", "llama-server.exe")
MODEL = os.path.join(LLM_DIR, "Hebatron.i1-IQ4_XS.gguf")
PORT = 8766
CONTEXT = 16384


def available() -> bool:
    return os.path.exists(SERVER) and os.path.exists(MODEL)


class LocalLLM:
    def __init__(self, port: int = PORT, context: int = CONTEXT):
        self.url = f"http://127.0.0.1:{port}"
        self.port, self.context, self.process = port, context, None

    def __enter__(self):
        if not available():
            raise RuntimeError(f"HEBATRON or llama.cpp is missing in {LLM_DIR}")
        log = open(os.path.join(LLM_DIR, "server.log"), "w", encoding="utf-8")
        self.process = subprocess.Popen(
            [SERVER, "-m", MODEL, "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.context),
             "--fit", "on", "-fa", "on", "--reasoning", "off", "--parallel", "1", "--no-webui"],
            stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.time() + 600  # loading 18 GB from disk can take a few minutes
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"llama-server stopped while loading; see {log.name}")
            try:
                if requests.get(self.url + "/health", timeout=2).status_code == 200:
                    return self
            except requests.RequestException:
                pass
            time.sleep(2)
        self.__exit__(None, None, None)
        raise RuntimeError("llama-server did not start in 10 minutes")

    def __exit__(self, *_):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(30)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def chat(self, messages, max_tokens: int = 1024, schema=None, temperature: float = 0.2) -> str:
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature, "top_p": 0.9}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        reply = requests.post(self.url + "/v1/chat/completions", json=body, timeout=1800)
        reply.raise_for_status()
        return reply.json()["choices"][0]["message"]["content"]

    def json(self, messages, schema, max_tokens: int = 1024):
        return json.loads(self.chat(messages, max_tokens, schema))
