# web-search MCP 評価ツール

Python 3.10+。評価ランナーは標準ライブラリのみで動作します。実際のMCP検索関数との接続には `adapter_example.py` の `search()` を書き換えてください。標準入力は `{"query":"...","top_k":5}`、標準出力は `{"results":[{"title":"...","url":"https://...","snippet":"..."}]}` のJSONです。stdoutにはログを出さないでください。

## 実行
```bash
python evaluate.py --cases cases.json --candidate-cmd "python adapter_example.py"
```
旧版比較:
```bash
python evaluate.py --cases cases.json --candidate-cmd "python adapter_new.py" --baseline-cmd "python adapter_old.py"
```
AI評価 (OpenAI互換Chat Completions API、通信・課金あり):
```bash
export EVAL_API_KEY="YOUR_KEY"
export EVAL_API_BASE="https://api.openai.com/v1"
export EVAL_MODEL="gpt-4.1-mini"
python evaluate.py --cases cases.json --candidate-cmd "python adapter_new.py" --baseline-cmd "python adapter_old.py" --judge
```

**標準出力（stdout）に評価結果をJSONで出力します。** `--format markdown` でMarkdown出力に変更できます。進捗はstderrに出力します。ファイル保存が必要な場合のみ `--output report.json` を指定すると `report.json` と `report.md` を生成します。指標は実行時間、出力トークン推定、旧版比削減率、重複URL、正解URLに基づくrecall@k/MRR、期待ドメイン一致、任意のAI関連性・回答可能性・改善提案です。`expected_urls` を各ケースに人手で追加しない限りrecall/MRRはN/Aです。AI判定は参考値であり人手評価と校正してください。トークンはtiktokenのcl100k_baseがあればそれを使用し、なければ文字数/4の粗い推定です。正確なモデル課金量ではありません。

推奨: 20〜50ケースを公式ドキュメント、技術検索、日本語、曖昧語、鮮度、エラーで層化し、旧版と同じケースで比較。削減率だけでなく正解発見率と回答可能性を同時に確認してください。MCPプロトコルの疎通・ツール発見はこのランナーでは未評価です。検索結果に機密情報を含めてAI judgeに送らないでください。

**注意**: 実MCPコード未提供のためアダプターは未接続です。検索を実施した評価結果は含まれていません。
