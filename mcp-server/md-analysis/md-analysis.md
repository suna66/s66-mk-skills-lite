# Markdown Analysis MCP 設計仕様 v0.2

## 1. 目的と位置づけ
MK DevTeamで扱うMarkdown仕様書・設計書・ADR等を、LLMに全文投入せず検索・構造解析・必要部分の原文抽出によってトークン消費を削減する。Mermaid・PlantUMLの図定義も検索・解析対象とする。

- 主目的：LLM入力トークンの削減
- 副目的：検索精度向上、ツール呼び出し回数削減
- 対象：ローカル `.md`、基本Markdown構文に限る `.mdx`
- 実装：Python 3.11+、MCP stdio、読み取り専用、外部API不要
- 初期検索：完全一致、キーワード、BM25。ベクトルDBは導入しない
- 意味的な矛盾・不足の判断：LLMとMK DevTeam Skillに委譲

### 責務境界
| 要素 | 責務 |
|---|---|
| Markdown Analysis MCP | Markdownと図定義の検索、構造解析、原文抽出、参照候補の列挙、出力予算管理 |
| Serena MCP | コードの意味解析・編集 |
| MK DevTeam Skill | 正本管理、工程手順、変更承認、成果物の更新 |
| LLM | 仕様の意味理解、矛盾・曖昧さ・不足の評価 |

Specを仕様の正本とし、MCPは文書の更新や独自の正本生成を行わない。

## 2. 公開MCPツール
初期版は3ツールとし、図の機能も既存ツールに統合する。

### 2.1 `search_docs`
Markdownのセクション、見出し、ファイル名、要件ID、図の要素名を横断検索する。

**入力例**
```json
{
  "query": "ユーザー認証",
  "paths": ["doc/spec", "doc/design"],
  "mode": "hybrid",
  "max_results": 10,
  "max_tokens": 1500,
  "include_content": false,
  "output_mode": "compact"
}
```

| 引数 | 型 | 既定値 | 説明 |
|---|---|---|---|
| `query` | string（必須） | - | 検索語・要件ID |
| `paths` | string[] | `["."]` | プロジェクトルートからの相対パス |
| `mode` | `exact` / `keyword` / `hybrid` | `hybrid` | 完全一致、キーワード、完全一致＋BM25 |
| `max_results` | integer | 10 | 最大返却件数 |
| `max_tokens` | integer | 1500 | JSONを含む概算出力トークン上限 |
| `include_content` | boolean | false | 抜粋を含めるか |
| `output_mode` | `compact` / `standard` / `full` | `compact` | 出力詳細度 |

**出力例（架空）**
```json
{
  "status": "ok",
  "query": "ユーザー認証",
  "total_matches": 8,
  "returned_matches": 1,
  "truncated": true,
  "results": [{
    "file": "doc/spec/auth.md",
    "section_id": "sec-a13f",
    "heading": "認証要件",
    "level": 2,
    "start_line": 35,
    "end_line": 78,
    "score": 0.94
  }],
  "next_cursor": "opaque-cursor"
}
```
`score`は相対的なランキング指標であり正解確率ではない。検索結果が上限を超えた場合は切り捨てを明示し、ページングで続きが取得できること。

### 2.2 `get_section`
セクションIDから必要なMarkdown原文だけを取得する。図を含む場合は原文または解析情報を選択できる。

**入力例**
```json
{
  "file": "doc/spec/auth.md",
  "section_id": "sec-a13f",
  "max_tokens": 2000,
  "include_children": true,
  "diagram_detail": "compact",
  "cursor": null
}
```

| 引数 | 型 | 既定値 | 説明 |
|---|---|---|---|
| `file` | string（必須） | - | 相対ファイルパス |
| `section_id` | string（必須） | - | セクション識別子 |
| `max_tokens` | integer | 2000 | 出力上限 |
| `include_children` | boolean | true | 下位見出しを含める |
| `diagram_detail` | `compact` / `structure` / `source` | `compact` | 図情報の返却方法 |
| `cursor` | string/null | null | 続きの取得位置 |

**出力例（架空）**
```json
{
  "status": "ok",
  "file": "doc/spec/auth.md",
  "section": {
    "id": "sec-a13f",
    "heading": "認証要件",
    "start_line": 35,
    "end_line": 78,
    "content": "## 認証要件\n..."
  },
  "truncated": false,
  "next_cursor": null
}
```

セクションは見出しから次の同レベル以上の見出しの直前までとする。フェンス内の`#`は見出しとみなさない。同名見出しは別IDにする。見出しのない文書は全体を1セクションとする。IDは文書バージョンと結び付け、更新による不整合時は再検索を要求する。長文は段落・ブロック境界で分割する。

### 2.3 `analyze_docs`
複数ファイルの候補探索、参照追跡、制約候補、図の構造抽出をMCP内部でまとめて実行する。

**入力例**
```json
{
  "query": "REQ-AUTH-003",
  "paths": ["doc/spec", "doc/design"],
  "analysis": ["related_sections", "references", "constraints", "diagrams"],
  "max_depth": 2,
  "diagram_detail": "compact",
  "max_tokens": 3000
}
```

| 引数 | 型 | 既定値 | 説明 |
|---|---|---|---|
| `query` | string（必須） | - | 調査語・要件ID |
| `paths` | string[] | `["."]` | 対象範囲 |
| `analysis` | string[] | `["related_sections"]` | 下記解析項目 |
| `max_depth` | integer | 1 | 参照追跡深度 |
| `diagram_detail` | `compact` / `structure` / `source` | `compact` | 図の詳細度 |
| `max_tokens` | integer | 3000 | 出力上限 |

解析項目：
- `related_sections`：関連セクションを抽出
- `references`：Markdownリンクと設定された要件IDの参照を抽出
- `constraints`：「必須」「禁止」「してはならない」「must」「shall」等のルールベース候補を抽出
- `diagrams`：Mermaid・PlantUMLの図種類、要素、関係を解析

**出力例（架空）**
```json
{
  "status": "ok",
  "query": "REQ-AUTH-003",
  "analysis_level": "structural",
  "summary": {"documents_scanned": 12, "related_sections": 4, "references_found": 3},
  "sections": [{"file": "doc/spec/auth.md", "section_id": "sec-a13f", "heading": "認証要件", "relevance": 0.98}],
  "constraints": [{"file": "doc/spec/auth.md", "line": 42, "text": "認証トークンの有効期限は30分以内とする。", "detection": "rule_based"}],
  "references": [{"source": "doc/design/auth.md", "target": "doc/spec/auth.md", "type": "markdown_link"}],
  "diagrams": [],
  "truncated": false,
  "next_cursor": null
}
```

内部処理：候補検索 → セクション順位付け → リンク・ID抽出 → 深度制限付き参照追跡 → 制約候補抽出 → 図解析 → 重複排除 → 出力予算適用。LLMによる要約は行わず、原文と機械的に確認できる関係を優先する。

## 3. Mermaid・PlantUML解析（v0.2）

### 対象
Markdownの `mermaid` / `plantuml` コードフェンスを検出する。外部 `.puml` 等の参照は初期版では追跡しない。

| 図種 | 優先度 | 抽出する情報 |
|---|---|---|
| フローチャート | 初期対応 | ノード、エッジ、ラベル、分岐条件 |
| シーケンス図 | 初期対応 | 参加者、メッセージ、呼び出し順 |
| クラス図 | 初期対応 | クラス、属性・メソッド、関連 |
| 状態遷移・ER・コンポーネント・ガント | 後続候補 | 対応文法とテストを追加してから構造化 |

**図の出力モード**
- `compact`：図言語・種類・要素名・件数・一致要素
- `structure`：ノード・エッジ・メッセージ等の関係
- `source`：図定義の原文

**Mermaid入力例**
````markdown
```mermaid
flowchart TD
    A[ログイン要求] --> B[認証処理]
    B --> C{認証成功?}
    C -->|Yes| D[トークン発行]
    C -->|No| E[エラー応答]
```
````

**構造化出力例**
```json
{
  "diagram_type": "flowchart",
  "language": "mermaid",
  "nodes": ["ログイン要求", "認証処理", "認証成功?", "トークン発行", "エラー応答"],
  "edges": [
    ["ログイン要求", "認証処理"],
    ["認証処理", "認証成功?"],
    ["認証成功?", "トークン発行", "Yes"],
    ["認証成功?", "エラー応答", "No"]
  ]
}
```

単純な図ではJSONが原文より長くなるため、図の規模と要求詳細度に応じて返却形式を選択する。解析できない構文は推測せず、`parse_status: "unsupported"`等を付け、必要なら原文取得へ誘導する。PlantUMLの`!include`やプリプロセッサは自動展開しない。図のレンダリング・画像認識・自動修正は対象外。

## 4. 内部構成とOSS

```text
Markdown Analysis MCP
├── MCP Interface (search_docs / get_section / analyze_docs)
├── Search Engine (exact / keyword / BM25)
├── Markdown Parser (headings / sections / links / requirement IDs)
├── Diagram Parser (Mermaid / PlantUML supported subset)
├── Analysis Engine (references / constraints / deduplication)
├── Token Budget Manager (count / prioritize / pagination)
└── Index & Cache (document / section / reference metadata)
```

| 技術 | 用途 |
|---|---|
| `mcp`（Python SDK） | MCPサーバー |
| `markdown-it-py` | Markdown構文・フェンス解析 |
| `ripgrep` | 高速文字列検索 |
| `rank-bm25` | セクション単位の順位付け |
| `tiktoken` | トークン数の概算 |
| `cachetools` | キャッシュ |
| `pydantic` | 入出力スキーマ |
| Mermaid/PlantUML対応パーサー | 対応図種の構造抽出。具体的な実装・互換性は検証して確定 |

初期版はオンデマンド解析＋ローカルキャッシュを基本とし、数千ファイル規模ではSQLite FTS5の採用を検討する。図の構文検証と構造抽出は別機能として扱う。

## 5. インデックスモデル

**Document**：`file_path`, `file_hash` (SHA-256), `modified_at`, `title`, `section_count`。

**Section**：`section_id`, `file_path`, `heading`, `level`, `start_line`, `end_line`, `content_hash`, `parent_id`, `search_text`。

**Reference**：`source_file`, `source_section`, `target`, `type`, `line`。

**Diagram**：`diagram_id`, `file_path`, `section_id`, `language`, `diagram_type`, `start_line`, `end_line`, `source_hash`, `parse_status`, `elements`, `relations`。

要件IDパターンはMCP実装へ埋め込まず、設定から与える。ファイル変更時はハッシュを確認してインデックスとセクションIDの有効性を更新する。

## 6. トークン削減ポリシー

| ツール | 既定予算 | 上限 |
|---|---:|---:|
| `search_docs` | 1,500 | 4,000 |
| `get_section` | 2,000 | 8,000 |
| `analyze_docs` | 3,000 | 8,000 |

- デフォルトは`compact`。必要に応じて`standard`、`full`または図の`structure`、`source`へ段階的に詳細化。
- JSONのキー・メタデータも予算に含める。トークン値は利用モデルに対する概算。
- 数値、単位、条件、例外、禁止、要件IDは意味的に短縮しない。
- 切り捨て時は`truncated: true`と`next_cursor`を返す。
- 未検索・パース失敗・未対応構文は「該当なし」と混同させない。
- 引用可能な原文のファイルパス・行番号を維持する。

## 7. 設定例

```yaml
project:
  root: "."
  include:
    - "**/*.md"
    - "**/*.mdx"
  exclude:
    - ".git/**"
    - "node_modules/**"
    - ".venv/**"
    - "**/.env*"
search:
  default_mode: "hybrid"
  max_results: 50
tokens:
  default_mode: "compact"
  search_docs: 1500
  get_section: 2000
  analyze_docs: 3000
  hard_limit: 8000
analysis:
  max_reference_depth: 3
  requirement_patterns:
    - "REQ-[A-Z]+-[0-9]+"
    - "FR-[0-9]+"
    - "NFR-[0-9]+"
diagrams:
  enabled: true
  languages: ["mermaid", "plantuml"]
  default_detail: "compact"
  include_expansion: false
cache:
  enabled: true
  max_entries: 1000
```

`project.root`の`.`はプロセスの作業ディレクトリに依存するため、起動引数または環境変数で明示指定できるようにする。

## 8. セキュリティ
- 起動時にプロジェクトルートを固定し、絶対パス・`..`・シンボリックリンク等によるルート外アクセスを拒否。
- OSレベルでも読み取り専用権限を適用。TOCTOUを考慮した安全なファイルオープンを行う。
- `.git`、`node_modules`、`.venv`、機密ファイル等を既定除外。
- ファイルサイズ、実行時間、結果件数、参照深度を制限。
- 任意コマンド実行・外部ネットワーク通信・図の自動レンダリング・PlantUML include展開は提供しない。
- Markdown・図の内容は信頼できない入力として扱い、MCPやエージェントへの指示として実行しない。

## 9. MK DevTeamとの連携
| Skill | 主な利用 |
|---|---|
| `mk-spec` | 既存仕様検索、関連要件・重複候補抽出 |
| `mk-design` | 関連Spec、ADR、図の構造・制約取得 |
| `mk-implement` | 要件と図の必要箇所を取得してSerenaへ引き継ぐ |
| `mk-review` | 仕様・図・実装の照合材料を取得 |
| `mk-verify` | 検証条件・要件ID・図中の経路を取得 |
| `mk-fix` | 不具合に関連する仕様・設計図を探索 |

MCPは検証根拠を提供するが、仕様の正誤判定、承認、修正は行わない。

## 10. テストと受け入れ条件

| 指標 | 初期目標（未実測） |
|---|---|
| LLM入力トークン削減率 | 30%以上 |
| 正しい対象セクションの特定 | 95%以上 |
| 定義済み要件IDの完全一致検索 | 100%（対象範囲が正常に解析された場合） |
| ルート外ファイルアクセス | 0件 |
| MCPによるファイル変更 | 0件 |
| ファイル更新の反映 | 次回検索時 |
| 未対応図構文 | 明示的に通知し、原文取得可能 |

比較対象：(A) Markdown全文直接読み取り、(B) Serena検索・読み取り、(C) 本MCP。固定した質問・リポジトリ版・モデルで、総トークン数、呼び出し回数、時間、正解セクション再現率、重要制約の見落としを比較する。図についてはノード・エッジ・参加者・メッセージ抽出の正解データを用意する。削減だけでなく正確性維持を採用条件とする。

## 11. 実装計画
1. Markdown解析・見出し／セクション抽出。
2. `search_docs`、完全一致・BM25。
3. `get_section`、ページング、トークン予算。
4. `analyze_docs`、リンク・要件ID・制約候補。
5. Mermaid・PlantUMLフェンス検出、図の検索。
6. フローチャート・シーケンス・クラス図の対応構文を段階的に実装。
7. キャッシュ、セキュリティ、ベンチマーク。

### 推奨ディレクトリ構成
```text
markdown-analysis-mcp/
├── pyproject.toml
├── README.md
├── config.yaml
├── src/markdown_analysis_mcp/
│   ├── __init__.py
│   ├── server.py
│   ├── models.py
│   ├── config.py
│   ├── parser.py
│   ├── diagram_parser.py
│   ├── indexer.py
│   ├── search.py
│   ├── analyzer.py
│   ├── references.py
│   └── token_budget.py
└── tests/
    ├── test_parser.py
    ├── test_diagrams.py
    ├── test_search.py
    ├── test_analyzer.py
    ├── test_references.py
    └── test_security.py
```

## 12. 未決定事項
- [ ] Mermaid・PlantUMLの構造解析に採用する具体的なパーサーと対応文法を検証する。
- [ ] `.mdx`固有のJSX等を解析対象に含めるか決める。
- [ ] 複数プロジェクトの切替方式を決める。
- [ ] 永続インデックスの必要性を実測で判断する。
- [ ] Mermaid・PlantUML以外の図形式（SVG等）の対応要否を決める。

---
本書はこれまでの会話で合意・提案した設計を統合した仕様案であり、実装・実測済みであることを意味しない。
