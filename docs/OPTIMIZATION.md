# Optimization Plan: Daily Summary Automation

## 🔍 Bottleneck Analysis
Based on real-time timing data:
- **School Menu / Weather:** < 1s (Negligible).
- **AI Summarization (Ollama/Qwen3.5:4b):** ~270s (4.5 minutes) per news section.
- **Total Potential Runtime:** ~18-20 minutes (Sequential processing of 4 AI tasks).

## 🚀 Optimization Strategy: Parallel Execution
Since each news category (US, Global, Market, S&P 500) is independent, we can process them in parallel to reduce the total AI wait time from ~18 minutes to ~4.5 minutes (the time of the slowest single summarization).

### Step 1: Background Jobs
Modify the news loop and S&P 500 section to run in the background using `&`.
```bash
(
    DATA=$(fetch_rss_data "$URL")
    SUMMARY=$(summarize_with_links "$DATA")
    echo "$SUMMARY" > "$TMP_FILE"
) &
```

### Step 2: Job Synchronization
Use the `wait` command to ensure all background AI tasks complete before entering the `flush_buffer` phase.

### Step 3: Temporary Storage
Use temporary files (`mktemp`) to store summaries from background subshells, as associative arrays cannot easily be updated across process boundaries.

## 🛠 Implementation Tasks
1. Create a `tmp` directory for session-specific summaries.
2. Refactor the `for` loop in `main()` to launch background jobs.
3. Parallelize the S&P 500 Deep-Dive.
4. Implement a `wait` block.
5. Re-assemble the `REPORT_BUFFER` and `REPORT_ORDER` from the temporary files to maintain the correct delivery sequence.

## 📈 Expected Result
- **Total Runtime:** ~5 minutes (a 75% improvement).
- **Resource Usage:** Parallel `ollama` requests will be queued or handled concurrently depending on GPU/system memory, but for a 4B model, concurrent execution is generally feasible on modern hardware.
