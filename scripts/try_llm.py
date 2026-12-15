"""Send one tiny request to the language model and show how long it took. Run: python scripts/try_llm.py"""
import sys
import time

sys.path.insert(0, ".")
from ema.config import load_env
from ema.errors import LLMError
from ema.llm import llm_from_env

load_env()
llm = llm_from_env()
if llm is None:
    sys.exit("LLM_API_KEY is not set in .env")
print("model:", llm.model, "| timeout:", llm.timeout, "seconds")
start = time.time()
try:
    print("reply:", llm.complete("Answer in five words or fewer.", "What is 2 plus 2?"))
except LLMError as e:
    print("failed:", e)
print(f"took {time.time() - start:.1f} seconds")