evaluate_models.py — benchmarking local Ollama models

Quick start
-----------

1. Install requirements and ensure `ollama` python client works on your machine and you can call the models locally.
   - This script expects `ollama` to be installed and configured (local Ollama daemon running and models pulled).

2. Run the benchmark (example):

   python evaluate_models.py --models gemma3:1b gemma3:4b phi4:latest --trials 3

3. Use `--stream` to benchmark streaming behavior (time-to-first-token is measured):

   python evaluate_models.py --models phi4:latest --trials 5 --stream

Azure comparison (optional)
---------------------------

To compare outputs/timings against an Azure LLM deployment, set these environment variables before running:

- AZURE_API_KEY (or AZURE_SUBSCRIPTION_KEY)
- AZURE_ENDPOINT (e.g. https://<your-resource>.cognitiveservices.azure.com/)
- AZURE_DEPLOYMENT (your model/deployment name)

Then pass `--azure` to the script:

   AZURE_API_KEY=... AZURE_ENDPOINT=... AZURE_DEPLOYMENT=... python evaluate_models.py --azure --models phi4:latest

Notes & tips
------------
- Output: the script writes a timestamped JSON file with all trials (full outputs and per-trial times) and a CSV summary in `eval_results/` by default.
- If the Azure SDK is not installed or credentials are missing, the Azure comparison will be skipped with a warning.
- The script uses simple character-length measures for output size. If you want token counts, install and use a tokenizer compatible with your models (e.g., tiktoken) and add tokenization hooks.

Safety and reproducibility
-------------------------
- Run with a small number of trials first to validate everything works locally.
- Use the `--prompts-file` argument to pass a list of test prompts.

If you'd like, I can:
- Add tokenization (token counts / tokens-per-second) with a tokenizer of your choice
- Add a small HTML report or CSV per-prompt breakdown
- Add a pytest-based smoke test that runs a single trial on each model
