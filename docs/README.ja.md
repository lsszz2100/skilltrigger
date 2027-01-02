<div align="center">

# skilltrigger

**あなたの Agent Skill は本当に発火しているか。測って確かめる。**

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-15803D)](../LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-555555)](../skilltrigger.py)
[![Tests: 84](https://img.shields.io/badge/tests-84%20passing-15803D)](../tests/test_skilltrigger.py)
[![Listed in awesome-claude-code-toolkit](https://img.shields.io/badge/awesome--claude--code--toolkit-listed-6b4fbb.svg)](https://github.com/rohitg00/awesome-claude-code-toolkit)
[![Featured on DevShelf](https://img.shields.io/badge/Featured%20on-DevShelf-blueviolet?style=flat-square&logo=googlechrome&logoColor=white)](https://devshelf.ritualdev.in/)
[![GitHub stars](https://img.shields.io/github/stars/lsszz2100/skilltrigger?style=social)](https://github.com/lsszz2100/skilltrigger/stargazers)

[English](../README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh.md)

</div>

スキルはエージェントが読み込んで初めて働きます。エージェントは起動時に各スキルの `name` と
`description` だけを読みます（段階的開示のレベル 1）。つまり発火は説明文がすべてを背負っています。
説明が曖昧なら使われず、広すぎれば見当違いの依頼で発火します。

`skilltrigger` は正解ラベル付きのクエリをエージェントに投げ、スキルが何回呼ばれたかを数え、クエリ
ごとの発火率と PASS/FAIL を表で返します。Agent Skills の文書が説明している評価ループを、依存
ライブラリなしの 1 ファイルにした道具です。

## クイックスタート

```sh
pipx install git+https://github.com/lsszz2100/skilltrigger
cd my-skill/          # SKILL.md と eval_queries.json のあるフォルダ
skilltrigger .
```

インストールもモデル呼び出しもなしでレポートの形だけ見るには、同梱のオフライン代役を使います。

```sh
python3 skilltrigger.py examples/weekly-report --agent demo --seed 11
```

```text
Skill: weekly-report   Queries: 12   Runs each: 3   Threshold: 0.50
Agent: demo
Note: demo agent is a local stand-in. No model was called; treat these numbers as a format preview only.

 #  Expect  Rate   Result  Query
------------------------------------------------------------------------
 1  yes     1/3    FAIL  Can you put together my weekly report from the repo? I need t…
 2  yes     3/3    PASS  what did I actually do this week — check my commits in ~/work…
 ...
 8  no      2/3    FAIL  Write a monthly report of Q4 revenue from this CSV.
 9  no      2/3    FAIL  Can you review this pull request and tell me whether the retr…
 ...

Passed 9/12 (75%) · false negatives 1 · false positives 2
```

実際の Claude Code CLI で実行する場合（ご自身の利用枠を消費します）:

```sh
skilltrigger examples/weekly-report              # claude -p "<クエリ>" --output-format json を実行
skilltrigger examples/weekly-report --jobs 4      # クエリ 4 件を同時に実行
skilltrigger my-skill --json --fail-under 0.9    # CI 向けレポート
skilltrigger my-skill --dry-run                  # 実行するコマンドだけ表示
skilltrigger my-skill --suggest                   # 失敗したクエリを単語単位で診断
```

## 評価ファイル

スキルフォルダの `eval_queries.json`（または `-q PATH`）は、Agent Skills 文書と同じ形式の JSON
配列です。

```json
[
  { "query": "Can you put together my weekly report from the repo? I need it for my 1:1.", "should_trigger": true },
  { "query": "Generate a changelog for v2.4.0 from the commits since the last tag.", "should_trigger": false }
]
```

- 20 件ほど。**発火すべき**クエリ 8〜10 件、**発火すべきでない**クエリ 8〜10 件。
- 否定例は**近い語を使うニアミス**が一番役に立ちます（`changelog from commits` と
  `weekly report from commits`）。
- 肯定例は丁寧な言い方と砕けた言い方を混ぜ、ドメイン名を直接言わない依頼も入れてください。
- 任意の `"split": "train"` / `"validation"` で分けると、`--split train` で調整し、検証セットで
  過学習を避けられます。

## 発火の判定

| エージェント | 実行方法 | 判定 |
| --- | --- | --- |
| Claude Code | 既定: `claude -p {query} --output-format json` | JSON 内の `Skill` ツール呼び出しの入力がこのスキル名か |
| その他の CLI | `--cmd 'my-agent run {query}'` | `--regex '"skill": "my-skill"'` で stdout を照合 |

クエリはシェルを通さず 1 引数として渡ります。`{query}` は分割済みの引数の中で置き換わるので、
クエリ内の引用符やシェル記号もそのまま文字として残ります。`{query}` のないコマンドには末尾に
クエリを付けます。

## オプション

| フラグ | 既定値 | 意味 |
| --- | --- | --- |
| `-q, --queries PATH` | `<skill>/eval_queries.json` | 評価クエリファイル |
| `--agent claude\|demo` | `claude` | Claude Code CLI またはオフライン代役 |
| `--cmd TEMPLATE` | — | 他エージェント用のコマンドテンプレート |
| `--regex PATTERN` | — | Claude JSON 判定の代わりに stdout の正規表現で判定 |
| `--runs N` | `3` | クエリごとの実行回数 |
| `--jobs N` | `1` | 一度に最大 N 件のクエリを並行実行（任意、レポートの順序はクエリファイルのまま） |
| `--threshold X` | `0.5` | 発火すべきは ≥ X、すべきでないは < X で合格 |
| `--timeout SEC` | `180` | 1 回の制限時間 |
| `--cwd DIR` | 現在のフォルダ | エージェント命令の作業フォルダ |
| `--split all\|train\|validation` | `all` | その split のクエリだけ実行 |
| `--fail-under X` | `1.0` | 合格率が X 未満なら終了コード 1 |
| `--save FILE` | — | 結果を JSON で保存（`--dry-run` 時を除く） |
| `--compare FILE` | — | 保存済みのレポートと比較（最大 5 MB） |
| `--fail-on-regression` | オフ | `--compare` でクエリが 1 件でも悪化したら終了コード 1 |
| `--md FILE` | — | Markdown レポートを保存（`-` なら表の代わりに stdout へ出力、`--dry-run` 時はスキップ） |
| `--badge FILE` | — | shields.io エンドポイント JSON バッジを保存（`-` なら表の後に出力） |
| `--suggest` | オフ | 説明の診断を追加 — 発火しなかったクエリにない単語、誤発火クエリと重なった単語、複数のクエリで繰り返された単語（`--dry-run` 時はスキップ） |
| `--json` | オフ | JSON レポート |
| `--dry-run` | オフ | 実行するコマンドだけ表示 |
| `--seed N` | `7` | demo エージェントの決定論的な抽選シード |

**終了コード:** `0` 全件合格（または合格率 ≥ `--fail-under`）、`1` 不足、`2` スキル・クエリ・オプション・
コマンドが使えない。

**並行実行。** クエリ同士は独立で、実際のエージェント呼び出しは 1 分以上かかることもあります。`--jobs 4`
はクエリ 4 件を同時に実行し、レポートはクエリファイルの順のままです。1 つのクエリ内の実行は引き続き
順番に行います。オフラインの demo エージェントは `--jobs` に関係なく同じ順序で抽選します。

## 前回の結果と比較する

スキルを変更する前に基準となるレポートを保存し、変更後に再評価します。以下はオフラインデモを同じ条件で 2 回実行した例です。

```bash
skilltrigger examples/weekly-report --agent demo --save baseline.json
skilltrigger examples/weekly-report --agent demo --compare baseline.json --fail-on-regression
```

```text
Baseline: baseline.json
Baseline demo: yes
Pass rate: 100.00% → 100.00% (+0.00 pp)
New: 0 · Removed: 0
No change since baseline.
```

## CI レポート: Markdown 要約とバッジ

CI の画面にそのまま出せる出力が 2 つあります。別のツールなしで GitHub Actions のジョブサマリーと README バッジを作れます。

```sh
skilltrigger my-skill --md "$GITHUB_STEP_SUMMARY" --badge badge.json --fail-under 0.9
cat badge.json
# {"schemaVersion": 1, "label": "skilltrigger", "message": "18/20 · 90%", "color": "green"}
```

- `--md FILE` は Markdown レポートを書きます。要約行、クエリごとの表、発火しなかった・誤って発火したクエリ、そして `--compare` を付けたときは基準との差分と変化したクエリの表まで入ります。`--md -` は端末の表の代わりにこのレポートを stdout へ出します（`--json` とは併用できません）。
- `--badge FILE` は shields.io エンドポイント JSON（schemaVersion 1）を書きます。README では `https://img.shields.io/endpoint?url=<badge.json の raw URL>` で表示します。色の帯: 100% brightgreen、90% 以上 green、75% 以上 yellowgreen、50% 以上 yellow、25% 以上 orange、それ未満 red。
- どちらのファイル出力も `--save` と同じく `--dry-run` ではスキップします。書けないパスなら終了コード 2 です。

## 説明の診断: `--suggest`

PASS/FAIL の表はどのクエリが失敗したかを教えます。`--suggest` はその理由を単語の単位で読み解きます。失敗したクエリを、いま `description` が使っている単語と突き合わせます。

```sh
skilltrigger examples/weekly-report --agent demo --seed 11 --suggest --fail-under 0
```

```text
Description diagnosis
  Description: 23 content words, 335 characters
  Missed triggers (1) — words the query uses that the description never says:
    - Can you put together my weekly report from the repo? I need to send it to my manager befo…
        missing: repo
  Unwanted triggers (2) — words shared with the description that pulled the query in; name that topic as out of scope:
    - Write a monthly report of Q4 revenue from this CSV.
        shared: report
    - Can you review this pull request and tell me whether the retry logic is right?
        shared: pull
```

- **発火しなかったクエリ**は、クエリの内容語（小文字・英字または数字 3 文字以上、一般語と口語の余りは除く）のうち説明に出てこないものを並べます。上の例ではクエリの `repo` が説明の `repository` とつながっていません。2 件以上のクエリで繰り返された単語は `Repeated across misses:` の行に別に並びます。それは貼り付ける語ではなく、説明にカテゴリとして入れるべき話題です。
- **誤発火したクエリ**は、説明がすでにクエリと共有している単語を並べます。その重なりが境界を書く場所です（「CSV を売上レポートにはしない」）。
- すべての語がすでに説明にあるのに失敗した場合は `missing: none` と表示します。語はあるので足さず、目的をはっきり書いてください（「Use when ...」）。
- `--md FILE`・`--md -` には `### Description diagnosis` の節（小さな表 2 つ）が加わり、`--suggest --json` はレポートに `suggestions` オブジェクトを足します: `description_words`、`description_chars`、`false_negatives`（各 `missing_words`・`overlap_words`）、`false_positives`（各 `shared_words`）、`repeated_missing_words`。
- 単語リストは demo エージェントと同じ小文字トークナイザを使うため、日本語・韓国語・中国語のクエリは多くが空のリストになります。文字数・語数はそのまま表示されます。
- 診断は表と基準比較の後、`--badge -` の行の前に出力され、`--dry-run` ではスキップします。

## 組み込むループ

1. ラベル付きのクエリを 20 件書く。
2. 実行し、発火しなかったクエリ（説明が狭い）と誤って発火したクエリ（広い）の 2 つのリストを読む。
3. 説明を直す。発火しない側にはユーザーの目的と使う言葉を足し、誤発火側には境界（「changelog は
   作らない」）を書く。失敗クエリの単語を貼らず、カテゴリを説明する。
4. train で繰り返し、validation で最良の版を選び、新しいクエリ数件で確認する。公式文書は 5 回
   ほどの反復を目安にしています。

出典: Agent Skills 文書の Optimizing skill descriptions と
[公開仕様](https://github.com/agentskills/agentskills/tree/main/docs/skill-creation)。

## この道具ではないもの

- **出力品質の評価器ではありません。**「発火したか」を答え、「答えは良かったか」は答えません。
- **セキュリティスキャナではありません。**他人のスキルは導入前に別途確認してください。
- **demo エージェントは代役です。**語の重なりをハッシュして発火率を真似るローカル装置で、実際の
  モデルについては何も言いません。demo の結果には常にプレビューの表示が付きます。
- **標本が小さいとぶれます。**1 クエリ 3 回は 0/3 と 3/3 は分かりますが 1/3 と 2/3 は苦手です。
  境界のクエリは `--runs` を増やしてください。
- 判定はエージェントのツール呼び出しの報告形式に依存します。Claude Code 判定は公式文書の JSON 形に
  従い、他のエージェントは `--regex` で合わせてください。

## 開発

```sh
python3 -m unittest discover -s tests -v
python3 skilltrigger.py examples/weekly-report --agent demo --seed 7
```

CI は Python 3.9–3.13 でテストを回し、例のスキルが demo 実行で合格するか確認します。

⭐ スキルが発火すべきときに発火する助けになったら、リポジトリに [Star](https://github.com/lsszz2100/skilltrigger/stargazers) をお願いします。Issue やアイデアも歓迎です。

[ライセンス](../LICENSE) · [変更履歴](../CHANGELOG.md) · [セキュリティ](../SECURITY.md) · [活動](ACTIVITY.md)
