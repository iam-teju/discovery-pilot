# Home services discovery engine (pilot)

Tags public posts about home services into occasion records, with a supporting
quote for every label and "unknown" wherever the text is silent.

## Files
- `schema.py`: the tagging schema
- `tagger.py`: the prompt, the model call and the quote check
- `test_offline.py`: validator and test checks that run without an API key
- `dev_cases.py`: invented development cases run against the model
- `batch.py`: tag a CSV of collected items into a private JSONL file
- `app.py`: Streamlit screen to paste one item and inspect the result

## Run locally
    pip install -r requirements.txt
    export OPENAI_API_KEY=...      # never commit this
    export OPENAI_MODEL=...        # a model that supports structured outputs
    python test_offline.py         # no key needed, run this first
    python dev_cases.py
    streamlit run app.py

## Data handling
Collected text lives in `private/`, which is git-ignored. Do not commit source
text to this repository.
