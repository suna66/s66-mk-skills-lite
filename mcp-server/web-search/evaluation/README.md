# web-search MCP 評価ツール

Python 3.11+。評価ランナー (`evaluate.py`) は標準ライブラリのみで動作します。実 MCP 実装 (`../web_search_mcp.py`) には `adapter.py` が接続済みです（独自実装を差し替える場合は `adapter_example.py` を参考にしてください）。標準入力は `{"action":"search","query":"...","top_k":5}` または `{"action":"fetch","url":"..."}`、標準出力は JSON です。stdout にはログを出さないでください。

## 実行
```bash
python3 evaluate.py \
  --cases cases.json \
  --fetch-cases fetch_cases.json \
  --candidate-cmd "uv run --quiet --script adapter.py"
```
旧版比較:
```bash
python3 evaluate.py --cases cases.json --candidate-cmd "uv run --quiet --script adapter.py" --baseline-cmd "python3 adapter_old.py"
```
AI評価 (OpenAI互換Chat Completions API、通信・課金あり):
```bash
export EVAL_API_KEY="YOUR_KEY"
export EVAL_API_BASE="https://api.openai.com/v1"
export EVAL_MODEL="gpt-4.1-mini"
python3 evaluate.py --cases cases.json --candidate-cmd "uv run --quiet --script adapter.py" --judge
```

**標準出力（stdout）に評価結果をJSONで出力します。** `--format markdown` でMarkdown出力に変更できます。進捗はstderrに出力します。ファイル保存が必要な場合のみ `--output report.json` を指定すると `report.json` と `report.md` を生成します。指標は実行時間、出力トークン推定、旧版比削減率、重複URL、正解URLに基づくrecall@k/MRR、期待ドメイン一致、任意のAI関連性・回答可能性・改善提案です。`expected_urls` を各ケースに人手で追加しない限りrecall/MRRはN/Aです。AI判定は参考値であり人手評価と校正してください。トークンはtiktokenのcl100k_baseがあればそれを使用し、なければ文字数/4の粗い推定です。正確なモデル課金量ではありません。

推奨: 20〜50ケースを公式ドキュメント、技術検索、日本語、曖昧語、鮮度、エラーで層化し、旧版と同じケースで比較。削減率だけでなく正解発見率と回答可能性を同時に確認してください。MCPプロトコルの疎通・ツール発見はこのランナーでは未評価です。検索結果に機密情報を含めてAI judgeに送らないでください。
