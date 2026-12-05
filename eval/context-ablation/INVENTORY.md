# 棚卸し: エージェントが読みうる非構造化テキスト

監査開始時点（commit 9354085）。AGENTS.md / CLAUDE.md / `.cursor/rules` / `.cursorrules` / スキル（`.claude/skills` 等）は **0 件**。
エージェントが読みうるのは以下の Markdown 7 本（合計 91,848 B）。

| ファイル | バイト | 種別 | 処置 |
| --- | ---: | --- | --- |
| spec.md | 53,918 | 仕様書 | **削除**（下表の通り全節が「言い換え」「強制可能→テスト化済み」「古い」のいずれか） |
| docs/adr/0001-claude-cli-auth-and-billing.md | 5,960 | ADR | 強制可能部分はテスト化。コンテキストには載せず、人間向けの決定記録として残す |
| docs/adr/0002-chat-tool-calling-via-local-llm.md | 6,736 | ADR | 同上 |
| docs/adr/0003-save-and-reset-session-flow.md | 4,790 | ADR | 同上 |
| docs/adr/0004-uvicorn-ctrl-c-shutdown-strategy.md | 5,360 | ADR | 同上（※テスト化の過程で実バグを検出） |
| README.md | 8,479 | 利用者向け | 残す。古い記述 2 件を修正し、記載フラグの実在をテストで強制 |
| docs/audio-setup.md | 6,605 | 利用者向け（機材ガイド） | 残す（評価対象外と事前登録） |

## spec.md の記述別分類

凡例: **P** = コード・型の言い換え（削除）、**E** = 機械的に強制可能（テスト/リントへ移してから削除）、
**J** = 判断を要する（簡潔なら残す候補）、**S** = 古い・コードと矛盾（削除）

| 節 | 内容 | 分類 | 移行先 / 理由 |
| --- | --- | --- | --- |
| §1 概要・課題 | 目的、旧ワークフロー | P | README と重複 |
| §2 アーキテクチャ図 | モジュール構成 | P | パッケージ構成そのもの |
| §3.1–3.2 音声/文字起こしチェックリスト | 16kHz, VAD, 5 秒チャンク | P/S | `Config` の既定値。5 秒チャンクは `step_duration`/`window_duration` に変わっており古い |
| §3.3.1/3.3.7 バックエンド表・auto 優先順位 | ローカル→agent→cli→api、cloud は明示のみ | E | `tests/test_backend_selection.py` |
| §3.3.2–3.3.4 実装コード片 | 古いモデル ID・SDK API | S | 実装と食い違い |
| §3.3.4 / ADR-0001 API キー除去 | `ANTHROPIC_API_KEY` を外して `claude -p` | E | `tests/test_claude_cli_backend.py` |
| §3.3.6 Backend 共通 API | ABC の列挙 | P | `backends/base.py` |
| §3.4 差分更新・プロンプト文面 | 新規発言のみ送る | P + E | プロンプトは `minutes.py` の定数。差分送信は `test_incremental_update_sends_only_new_entries` |
| §3.5 Map-Reduce 閾値 | 20000 / 30000 文字 | P | `chunking.py` の定数 |
| §3.6 設定ファイル例 | YAML 例 | E | `tests/test_config.py`（同梱 YAML のキーが `Config` に存在、例と雛形が一致） |
| §3.7 テンプレート・プレースホルダー | 5 種類、`{{date}}` 等 | E | `test_builtin_template_set`, `test_builtin_templates_render_all_placeholders` |
| §3.8 Web UI セキュリティ | Host / Origin / WS 検証 | E | `tests/test_web_security.py` |
| §3.9 チャットは別セッション | 議事録と混ざらない | E + J | 単一 system メッセージ・議事録プロンプト非混入をテスト化。方針は AGENTS.md に 1 行 |
| §3.10 セッション継続・破損検出 | キーワード検出→新 UUID | E | `test_session_error_retries_once_with_new_uuid` |
| §3.11 コスト可視化 | `total_cost_usd` 累計 | E | `test_cost_accumulates`, `test_non_json_falls_back_to_raw_text` |
| §3.12–3.14 各モード | transcript-only / from-file / input | P | `--help` と README |
| §4 技術要件・requirements.txt | 依存一覧 | S | pyproject と食い違い（fastapi 等が欠落） |
| §5.1 CLI 引数 | オプション一覧 | P/S | `--help` が正。README 記載フラグは `test_readme_flags_exist_in_cli` で強制 |
| §5.2 キー操作 | u/f/s/p/c/q/? | S | Web UI は q→R/G/D に変更済み。README も古かったので画面表示を参照する記述に変更 |
| §6 クラス設計・データクラス | シグネチャ列挙 | P/S | コードそのもの。`Config` は項目が古い |
| §7.1 出力テンプレート | Markdown 例 | P | `templates.py` |
| §7.2 出力ファイル構成 | session dir / history / simple | E | `test_session_dir_layout_and_history`, `test_simple_mode_writes_single_file` |
| §7.3–7.4 表示例・TUI 図 | 画面モック | P | |
| §8 エラーハンドリング表 | 9 項目 | S | 大半が未実装の願望（ディスク容量確認など） |
| §9 実装フェーズ | MVP / Phase 2 / 3 | S | 歴史的経緯。git 履歴で十分 |
| §10 手動テスト項目・シナリオ | 23 項目 | E/S | 自動化できるものはテスト化、マイク必須のものは自動化不能かつ指示として価値なし |
| §11.1 セキュリティ | 音声はローカル、キーは環境変数 | E + J | `test_audio_path_has_no_network_imports` + detect-secrets。方針 1 行を AGENTS.md へ |
| §11.3 コスト比較 | 料金・推奨 | S | §3.3.1 と auto 順序が矛盾 |
| §11.5 実装メモ | 非ブロッキング入力・スレッド構成 | P | |

## ADR の記述別分類

| ADR | 強制可能（テスト化） | 判断（残す候補） |
| --- | --- | --- |
| 0001 | API キー除去、`--bare` 不使用、JSON コスト抽出 | OAuth トークンを抜き出して API を直接叩かない（規約）。有料経路を auto で選ばない |
| 0002 | system メッセージ 1 つ、reasoning_content を返さない、tool 結果のフィードバック、議事録 system_prompt 非混入 | 検索するかはモデルに任せる（アプリ側ヒューリスティクスを持たない） |
| 0003 | リセットで状態クリア・セッション再発行・保存 | 会議の区切りは明示操作で（沈黙検出などのヒューリスティクスにしない）、サーバーは落とさない |
| 0004 | uvicorn がシグナルハンドラを奪わない | — |

ADR-0004 の振る舞いをテスト化した時点で、uvicorn 0.29 以降は `install_signal_handlers` ではなく
`capture_signals` でハンドラを上書きするため、**ADR の対策が現行の依存で無効になっていた**ことが判明した
（ADR 自身が「悪い点」で予告していた事態。文章は存在したが誰も気付けなかった）。修正済み。

## 残した判断事項（AGENTS.md）

候補はルート 455 B + ドメイン規則 924 B。アブレーション（REPORT.md）でドメイン規則は削減ルール不合格となり削除、ルート 455 B のみ残した。
