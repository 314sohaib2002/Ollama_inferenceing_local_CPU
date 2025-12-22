"""
evaluate_models.py

Usage examples:
  python evaluate_models.py --models gemma3:1b gemma3:4b phi4:latest --trials 3
  python evaluate_models.py --models gemma3:1b phi4:latest --prompts prompts.txt --trials 5 --stream
  AZURE_API_KEY=... AZURE_ENDPOINT=... AZURE_DEPLOYMENT=... python evaluate_models.py --azure --models phi4:latest --trials 2

What it does:
 - Runs repeated prompts against specified models using `ollama.chat`.
 - Measures time to first token (if streaming enabled), total time to completion, and output size.
 - Saves a per-trial JSON file and a summary CSV.
 - Optionally sends the same prompts to Azure OpenAI (if env vars are configured and SDK installed) to compare output and timing.

"""
import argparse
import csv
import json
import os
import statistics
import sys
import time
from datetime import datetime
from typing import List, Dict, Optional, Any

try:
    from ollama import chat
except Exception as e:
    print("ERROR: Failed importing ollama. Install and configure Ollama client. Exception:", e)
    sys.exit(1)

# Optional Azure integration
AZURE_API_KEY = os.environ.get("AZURE_API_KEY") or os.environ.get("AZURE_SUBSCRIPTION_KEY")
AZURE_ENDPOINT = os.environ.get("AZURE_ENDPOINT")
AZURE_DEPLOYMENT = os.environ.get("AZURE_DEPLOYMENT")

azure_available = False
azure_client = None
if AZURE_API_KEY and AZURE_ENDPOINT and AZURE_DEPLOYMENT:
    try:
        from openai import AzureOpenAI

        azure_client = AzureOpenAI(api_key=AZURE_API_KEY, azure_endpoint=AZURE_ENDPOINT)
        azure_available = True
    except Exception as e:
        print("Azure SDK not available or failed to initialize:", e)
        azure_available = False

DEFAULT_PROMPTS = [
    "Why is the sky blue?",
    "Explain the causes and consequences of plate tectonics in 3 paragraphs.",
    "Write a short poem (4 lines) about cooperation in teams, with friendly tone."
]


def now_iso():
    return datetime.now().isoformat(timespec='seconds').replace(':', '-')


def run_non_stream(model: str, prompt: str, timeout: Optional[int] = None) -> Dict[str, Any]:
    messages = [{"role": "user", "content": prompt}]
    start = time.perf_counter()
    try:
        response = chat(model=model, messages=messages, stream=False)
        total = time.perf_counter() - start
        # response may be a ChatResponse or dict
        content = None
        try:
            content = response['message']['content']
        except Exception:
            try:
                content = response.message.content
            except Exception:
                content = str(response)
        return {
            "model": model,
            "prompt": prompt,
            "time_total_s": total,
            "time_to_first_token_s": None,
            "output": content,
            "output_len_chars": len(content) if content else 0,
            "error": None,
        }
    except Exception as e:
        return {
            "model": model,
            "prompt": prompt,
            "time_total_s": None,
            "time_to_first_token_s": None,
            "output": None,
            "output_len_chars": 0,
            "error": str(e),
        }


def run_stream(model: str, prompt: str, timeout: Optional[int] = None) -> Dict[str, Any]:
    messages = [{"role": "user", "content": prompt}]
    start = time.perf_counter()
    first_token_time = None
    out_parts = []
    try:
        for part in chat(model, messages=messages, stream=True):
            # Each part typically has {'message': {'content': '...'}}
            if not first_token_time:
                first_token_time = time.perf_counter() - start
            try:
                content_piece = part['message']['content']
            except Exception:
                try:
                    content_piece = part.message.content
                except Exception:
                    content_piece = str(part)
            out_parts.append(content_piece)
        total = time.perf_counter() - start
        content = ''.join(out_parts)
        return {
            "model": model,
            "prompt": prompt,
            "time_total_s": total,
            "time_to_first_token_s": first_token_time,
            "output": content,
            "output_len_chars": len(content),
            "error": None,
        }
    except Exception as e:
        return {
            "model": model,
            "prompt": prompt,
            "time_total_s": None,
            "time_to_first_token_s": first_token_time,
            "output": None,
            "output_len_chars": 0,
            "error": str(e),
        }


def run_azure(prompt: str) -> Dict[str, Any]:
    if not azure_available:
        return {"available": False, "error": "Azure not configured or SDK not installed"}
    start = time.perf_counter()
    try:
        response = azure_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model=AZURE_DEPLOYMENT,
            max_completion_tokens=2048,
        )
        total = time.perf_counter() - start
        content = response.choices[0].message.content
        return {
            "available": True,
            "time_total_s": total,
            "output": content,
            "output_len_chars": len(content) if content else 0,
            "error": None,
        }
    except Exception as e:
        return {"available": True, "error": str(e)}


def summarize_trials(trials: List[Dict[str, Any]]) -> Dict[str, Any]:
    # Compute stats for time_total and time_to_first_token
    totals = [t['time_total_s'] for t in trials if t.get('time_total_s') is not None]
    firsts = [t['time_to_first_token_s'] for t in trials if t.get('time_to_first_token_s') is not None]
    out = {
        "n_trials": len(trials),
        "n_success": len(totals),
        "time_total_mean_s": statistics.mean(totals) if totals else None,
        "time_total_median_s": statistics.median(totals) if totals else None,
        "time_total_min_s": min(totals) if totals else None,
        "time_total_max_s": max(totals) if totals else None,
        "time_total_stdev_s": statistics.stdev(totals) if len(totals) > 1 else 0.0,
        "time_to_first_mean_s": statistics.mean(firsts) if firsts else None,
        "time_to_first_median_s": statistics.median(firsts) if firsts else None,
        "time_to_first_min_s": min(firsts) if firsts else None,
        "time_to_first_max_s": max(firsts) if firsts else None,
        "time_to_first_stdev_s": statistics.stdev(firsts) if len(firsts) > 1 else 0.0,
    }
    return out


def write_results(output_dir: str, results: Dict[str, Any]):
    os.makedirs(output_dir, exist_ok=True)
    ts = now_iso()
    json_path = os.path.join(output_dir, f"results_{ts}.json")
    summary_csv = os.path.join(output_dir, f"summary_{ts}.csv")

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # Write summary CSV with one row per model/prompt/stream setting
    with open(summary_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        header = [
            'model', 'prompt_short', 'stream', 'n_trials', 'n_success',
            'time_total_mean_s', 'time_total_median_s', 'time_total_min_s', 'time_total_max_s', 'time_total_stdev_s',
            'time_to_first_mean_s', 'time_to_first_median_s'
        ]
        writer.writerow(header)
        for key, val in results['summaries'].items():
            model, prompt_idx, stream_flag = key.split('|')
            prompt_short = val.get('prompt_short', '')
            s = val.get('summary', {})
            row = [
                model, prompt_short, stream_flag, s.get('n_trials'), s.get('n_success'),
                s.get('time_total_mean_s'), s.get('time_total_median_s'), s.get('time_total_min_s'), s.get('time_total_max_s'), s.get('time_total_stdev_s'),
                s.get('time_to_first_mean_s'), s.get('time_to_first_median_s')
            ]
            writer.writerow(row)

    print(f"Saved JSON results to: {json_path}")
    print(f"Saved CSV summary to: {summary_csv}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Benchmark local Ollama models and optionally Azure.")
    parser.add_argument('--models', nargs='+', default=["gemma3:1b", "gemma3", "phi4:latest"], help='Model identifiers to benchmark')
    parser.add_argument('--prompts', nargs='*', help='Inline prompts to use')
    parser.add_argument('--prompts-file', help='Path to a file with one prompt per line')
    parser.add_argument('--trials', type=int, default=3, help='Number of trials per prompt per model')
    parser.add_argument('--stream', action='store_true', help='Use streaming mode when supported (measures time to first token)')
    parser.add_argument('--azure', action='store_true', help='If set and Azure is configured, also query Azure deployment for comparison')
    parser.add_argument('--output-dir', default='eval_results', help='Directory to write JSON and CSV reports')
    args = parser.parse_args(argv)

    if args.prompts_file:
        with open(args.prompts_file, 'r', encoding='utf-8') as f:
            prompts = [line.strip() for line in f if line.strip()]
    elif args.prompts and len(args.prompts) > 0:
        prompts = args.prompts
    else:
        prompts = DEFAULT_PROMPTS

    print("Benchmark configuration:")
    print(" Models:", args.models)
    print(" Prompts:", [p[:80] for p in prompts])
    print(" Trials:", args.trials)
    print(" Streaming:", args.stream)
    print(" Azure comparison:", args.azure and azure_available)

    all_results = {
        'meta': {
            'timestamp': now_iso(),
            'models': args.models,
            'n_trials': args.trials,
            'stream': args.stream,
            'azure_enabled': args.azure and azure_available,
        },
        'trials': [],
        'summaries': {}
    }

    for model in args.models:
        for i, prompt in enumerate(prompts):
            trials = []
            for t in range(args.trials):
                print(f"Running trial {t+1}/{args.trials} for model={model} prompt_idx={i} ...")
                if args.stream:
                    r = run_stream(model, prompt)
                else:
                    r = run_non_stream(model, prompt)
                r['trial'] = t + 1
                r['model'] = model
                r['prompt_idx'] = i
                trials.append(r)
                all_results['trials'].append(r)

            summary = summarize_trials(trials)
            all_results['summaries'][f"{model}|{i}|{args.stream}"] = {
                'prompt_short': (prompt[:120] + '...') if len(prompt) > 120 else prompt,
                'summary': summary,
                'trials': trials,
            }

            # Optional Azure comparison for this prompt
            if args.azure:
                azure_res = run_azure(prompt)
                all_results['summaries'][f"{model}|{i}|{args.stream}"]['azure'] = azure_res

    write_results(args.output_dir, all_results)
    print("Done.")


if __name__ == '__main__':
    main()
