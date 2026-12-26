# System Checklist

**Result: 8 pass, 0 warn, 0 fail**

| Check | Status | Detail |
|---|---|---|
| required secrets | PASS | all present |
| optional provider secrets | PASS | all present |
| Gemini quota fallback | PASS | fallback critics available: ['OPENROUTER_API_KEY', 'GROQ_API_KEY', 'NVIDIA_API_KEY', 'ORCAROUTER_API_KEY'] |
| link keeper consistency | PASS | 2 entries, no duplicates |
| keeper/state sync | PASS | keeper and state agree on uploaded videos |
| queue duplicates | PASS | no queued link is locked |
| ffmpeg rubberband (pitch) | PASS | available |
| cleanvoice balance | PASS | 11.0 minutes left |
