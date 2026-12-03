# MugeStudio バックエンド週次作業レポート

- **作成日**: 2026年12月1日
- **担当領域**: Backend（データベース設計・APIサーバー実装・GitHubテンプレート整備）
- **作業ブランチ**: `be-v01`（`BE_Iimen01` および最新 `fe-v0.1` の内容を取り込み済み）
- **使用技術**: Python 3.12 (`requires-python >= 3.11`) / FastAPI / Uvicorn / `uv` / SQLite 3.50+（Python標準 `sqlite3`）/ `httpx` / `pytest`

---

## 1. 今週のタスクと達成状況

| # | 今週の担当タスク | ステータス | 主な成果物 |
| --- | --- | --- | --- |
| 1 | **Implement Database with SQLite** | 完了 | SQLite版 `BE/schema.sql`（9テーブル `STRICT` モード）、接続・トランザクション層、初期シード、`BE/db/template.db`（128 KB） |
| 2 | **Implement API Backend for AI Service** | 完了 | `/api/ai-services` CRUD・疎通確認、Provider Adapter層（Dummy / ACE-Step / Gemini Lyria）、非同期生成ジョブ API、HTTP `Range` 対応音声配信 API、既存 Read API |
| 3 | **Template backend and the database file to GitHub** | 完了（最終READMEコミットのみPush待ち） | `.gitignore` 整備、`BE/pyproject.toml` / `requirements.txt` / `.env.example`、`BE/db/template.db`、初心者向け詳細英語 `BE/readme.md` |

---

## 2. 事前調査で判明した課題と対応

実装開始前にリポジトリ全体を精査し、以下の3点の課題を特定して最初に解消しました。

1. **ブランチ間の差分**
   - `be-v01` には `BE_Iimen01`（最新の `fe-v0.1` を含む）にある `/ai-services` 管理画面、デモWAV音源（3ファイル）、および設計資料（`.docs/architecture.md`、`.docs/mugestudio-backend-schema-v3.en.md`）が未反映でした。
   - **対応**: `main` ブランチをクリーンに保ったまま `be-v01` に `BE_Iimen01` をコンフリクトなくマージしました（コミット `a00791a`）。
2. **スキーマのDB方言の不一致**
   - 当初の `BE/schema.sql` は PostgreSQL 構文（`TIMESTAMPTZ`, `now()`, `BYTEA`, `JSONB`, `'{}'::jsonb`, `octet_length()`）で記述されており、SQLite では実行できませんでした。
   - **対応**: PostgreSQL 構文の厳密な整合性制約（複合外部キー・状態CHECK・部分ユニークインデックス）を継承しつつ、SQLite 3.37+ の `STRICT` テーブルおよび `json_valid()` を用いた SQLite 版へ刷新しました。
3. **ルート `.gitignore` の未整備**
   - 既存の `.gitignore` には `*.o` と `*.ali` のみしか記載がなく、`.venv/`、`node_modules/`、`.env`（APIキー）、稼働用DBやWALファイルが誤コミットされるリスクがありました。
   - **対応**: 作業の最初に `.gitignore` を全面整備し、`git check-ignore -v` で除外・追跡ルールを検証しました。

---

## 3. 主要な技術的意思決定

チーム設計議論を通じて、今後の実AI音声生成とチーム開発運用を見据えた以下の方針を決定しました。

### 3-1. バックエンド技術スタック：Python + FastAPI + 標準 `sqlite3`
- **選定理由**: 既存の設計資料（`BE/readme.md`・`schema-v3`）と一致し、将来的にローカル連携する **ACE-Step 1.5** も Python (`uv`) エコシステムであるため環境統一が容易。また Python 標準の `sqlite3`・`wave`・`hashlib` により外部ネイティブビルド依存を排除でき、Windows / Ubuntu 混在チームでも `uv sync`（または `pip install -r requirements.txt`）で確実に動作する。

### 3-2. 音声データの保存方式：ローカルファイル保存 ＋ DB相対パス管理
DB内 `BLOB` 保存案（旧 `schema.sql`）とローカルファイル＋相対パス案（`schema-v3`）を比較し、**ローカルファイル保存 ＋ SQLite にはメタデータと相対パス（`audio_assets.relative_path`）のみ保存** を採用しました。

| 評価観点 | DB内 BLOB 方式 | ローカルファイル ＋ 相対パス方式（採用） |
| --- | --- | --- |
| 実AI音声サイズ（6MB〜35MB/曲） | 同期 `sqlite3` 読込でイベントループ阻害・メモリスパイク | ファイルストリーム配信でメモリ消費ほぼゼロ |
| ブラウザのシーク再生（HTTP `Range`） | `SUBSTR` 切り出しの自前実装が必要でI/O非効率 | FastAPI `FileResponse` が `206 Partial Content` に標準自動対応 |
| GitHub へのテンプレートDB提出 | デモWAV込みで1MB超になりバイナリdiffが肥大化 | メタデータのみで **128 KB** の軽量な単一ファイルを維持可能 |
| 生成途中クラッシュ時の安全性 | DB肥大化・トランザクション長時間ロック | `.part` 一時書込 → WAV検証 → `os.replace` でアトミック確定 |

### 3-3. テンプレートDB（Git管理）と稼働DB（Git除外）の分離運用
- **Git管理対象**: `BE/db/template.db`（シード投入後に `PRAGMA journal_mode = DELETE; VACUUM;` で単一ファイル化）
- **Git除外対象**: `BE/data/mugestudio.db`、`*.db-wal`、`*.db-shm`、`BE/data/audio/`
- **自動初期化**: FastAPI 起動時の `lifespan` フックで `BE/data/mugestudio.db` が存在しない場合のみ `BE/db/template.db` を自動コピーし、既存の稼働DBは上書きせず保護する仕組みを実装しました。

### 3-4. セキュリティ設計
- **SSRF対策**: `POST / PATCH /api/ai-services` で URL を検証し、`local` は loopback（`127.0.0.1` / `localhost` / `::1`）のみ、`cloud` は `https://` かつプライベートIP・ループバックIPを拒否。生成リクエストでは生URLを受け取らず登録済み `serviceId` のみを受け付ける。
- **秘密情報保護**: クラウドAPIキーは DB・ブラウザに一切保存せず、`BE/.env`（Git除外）の環境変数名（`secret_ref`）のみをDBに保持。レスポンスには `hasSecret: boolean` のみ返却。
- **パストラバーサル防止**: `app/config.py` の `resolve_safe_audio_path()` で `BE/data/audio/` 配下に収まることを検証してから配信。

---

## 4. 実装内容の詳細

### Step 1: Git安全対策と FastAPI プロジェクト雛形（コミット `091b4ae`）
- ルート `.gitignore` の整備（`.venv/`, `node_modules/`, `.env*`, `BE/data/`, `*.db`, `*.db-wal`, `*.db-shm` を除外し、`!BE/db/template.db` と `!.env.example` を許可）
- `BE/pyproject.toml`（`uv` 対応）・`BE/requirements.txt`（`pip` 互換）・`BE/uv.lock`・`BE/.env.example` の作成
- `BE/app/config.py`（環境変数読込・パス解決）、`BE/app/http_utils.py`（共通レスポンス `{ "data": ... }` / `{ "error": ..., "errorCode": ... }`・例外ハンドラ）、`BE/app/main.py`（CORS設定・`/health`・`/api/health`）の作成

### Step 2: SQLite データベース実装 & `template.db` 生成（コミット `f38705a`）
- **`BE/schema.sql`** に以下の 9 テーブル（すべて `STRICT`）と 7 インデックス＋1 部分ユニークインデックスを定義：
  1. `projects`（プロジェクト情報・BPM・キー・UI表示属性）
  2. `tracks`（トラック情報・`UNIQUE(project_id, id)`）
  3. `audio_assets`（音声メタデータ・`relative_path`・`sha256`・`duration_ms`・`waveform_peaks_json`）
  4. `clips`（タイムライン配置・複合外部キー `(project_id, track_id)`）
  5. `ai_services`（AIサービス設定・部分ユニークインデックス `uq_ai_services_single_default`）
  6. `generations`（非同期生成ジョブ・`UNIQUE(project_id, version_no)`・`provider_task_id`・状態CHECK）
  7. `generation_inputs`（参照音源スナップショット）
  8. `storage_items`（Storage画面向けフォルダ/ファイル階層・自己参照FK）
  9. `project_logs`（プロジェクト操作履歴）
- **`BE/app/db/client.py`**: `isolation_level=None` で接続し、`PRAGMA foreign_keys = ON`・`busy_timeout = 5000`・稼働DB向け `WAL` モード・`BEGIN IMMEDIATE` トランザクションラッパー・`version_no` 採番関数を実装。
- **`BE/app/db/seed.py`**: Python 標準 `wave` モジュールで `FE/public/demo-audio/*.wav`（3曲）から実測サイズ（352,844 bytes）・8,000 ms・22.05 kHz・SHA-256・36点の波形ピークを自動算出し、初期シードデータ（`dummy-audio`, `ace-step-local`, `gemini-lyria-cloud`、`midnight-in-kyoto` プロジェクト一式）を冪等投入。
- **`BE/app/db/bootstrap.py` & `build_template.py`**: `uv run python -m app.db.build_template` で **`BE/db/template.db`（128.0 KB）** を生成し、`app/main.py` の `lifespan` へ自動コピー処理を接続。

### Step 3: AI Service 用 API バックエンド実装（コミット `d275102`）

#### 非同期生成フロー
```mermaid
sequenceDiagram
  participant FE as Next.js Frontend
  participant API as FastAPI Backend
  participant DB as SQLite
  participant P as Provider Adapter

  FE->>API: POST /api/projects/{projectId}/generations
  API->>DB: BEGIN IMMEDIATE -> version_no採番 & status='queued' 保存
  API-->>FE: 202 Accepted (generationId, pollUrl)
  API->>P: BackgroundTasksで非同期実行 (status='running')
  P-->>API: 音声アセット返却 / アトミック保存
  API->>DB: status='succeeded', audio_assets & project_logs 更新
  FE->>API: GET /api/generations/{generationId}
  API-->>FE: 200 OK (status='succeeded', audioUrl, waveformPeaks)
  FE->>API: GET /api/storage/files/{assetId}/content (Range対応)
  API-->>FE: 206 Partial Content (WAVストリーム)
```

#### 実装済み API エンドポイント一覧（全 17 エンドポイント）

| カテゴリ | Method | Endpoint | 概要 |
| --- | --- | --- | --- |
| Health | `GET` | `/health`, `/api/health` | サーバー稼働・Python/SQLite バージョン確認 |
| AI Services | `GET` | `/api/ai-services` | 登録済み AI サービス一覧取得（`hasSecret` のみ返却） |
| AI Services | `POST` | `/api/ai-services` | AI サービス追加（SSRF URL 検証付き） |
| AI Services | `PATCH` | `/api/ai-services/{serviceId}` | 設定更新・有効切替・デフォルト変更（既定の無効化禁止） |
| AI Services | `DELETE` | `/api/ai-services/{serviceId}` | AI サービス削除（最後の1件・既定サービスは `409` で保護） |
| AI Services | `POST` | `/api/ai-services/{serviceId}/health` | サーバー経由の疎通確認＋DBの `connection_status` 更新 |
| Generations | `POST` | `/api/projects/{projectId}/generations` | 非同期生成ジョブ開始（`202 Accepted`、`hum`→`humming` 正規化） |
| Generations | `POST` | `/api/generations` | `projectId` をボディ指定する互換エイリアス |
| Generations | `GET` | `/api/projects/{projectId}/generations` | プロジェクトの生成履歴一覧取得 |
| Generations | `GET` | `/api/generations/{generationId}` | 生成ステータス・結果・波形ピークのポーリング取得 |
| Generations | `PATCH` | `/api/generations/{generationId}` | クリップ名・プロンプト・設定メタデータの編集保存 |
| Generations | `POST` | `/api/generations/{generationId}/cancel` | 実行中/待機中ジョブのキャンセル |
| Storage | `GET` | `/api/storage` | フォルダ・ファイル階層一覧取得 |
| Storage | `GET` | `/api/storage/files/{assetId}/content` | `FileResponse` による音声配信（HTTP `Range` / `206` 対応） |
| Projects | `GET` | `/api/projects` | プロジェクト一覧（トラック数集計付き） |
| Projects | `GET` | `/api/projects/{projectId}` | 単一プロジェクト詳細取得 |
| Projects | `GET` | `/api/projects/{projectId}/logs` | プロジェクト操作ログ一覧取得 |

#### Provider Adapter 層の実装
- **`DummyProvider`（`app/providers/dummy.py`）**: オフライン動作。`instrument` に応じてデモWAVアセットを返し、プロンプトに `[fail]` を含めることで失敗遷移テストも可能。
- **`AceStepProvider`（`app/providers/ace_step.py`）**: `GET /health`、`POST /release_task`（`provider_task_id` 保存）、`POST /query_result` ポーリング、`GET /v1/audio` ダウンロード＆アトミック保存を実装。
- **`GeminiLyriaProvider`（`app/providers/gemini_lyria.py`）**: サーバー環境変数 `GEMINI_API_KEY` を読み込み、Gemini Interactions API 呼び出し＋Base64音声デコード＆アトミック保存を実装。

### Step 4: ドキュメント整備（コミット `1c06d65`）
- **`BE/readme.md`** を初心者でも迷わず構築・利用できる詳細な英語ドキュメントとして全面刷新：
  - アーキテクチャ図（Mermaid）・ディレクトリ構成解説
  - Windows (PowerShell) / Ubuntu・macOS (Bash) 双方の `uv` / `pip` 別セットアップ手順
  - `db/template.db` と `data/mugestudio.db` の分離運用・再生成・リセット手順
  - 全 API 一覧と `curl` リクエスト/レスポンス実例
  - ACE-Step 1.5 / Gemini Lyria 接続ガイド、テスト実行手順、トラブルシューティング

---

## 5. テスト・検証結果

`uv run --directory MugeStudio\BE pytest -v` を実行し、**全 8 件パス（0 failed）** を確認しました。

| テストファイル | テストケース | 検証内容 | 結果 |
| --- | --- | --- | --- |
| `tests/test_health.py` | `test_health_endpoint_returns_ok` | `/api/health` が `200` とステータス情報を返すこと | PASS |
| `tests/test_health.py` | `test_unknown_route_returns_standard_404_envelope` | 未定義ルートが統一404形式（`error` / `errorCode`）を返すこと | PASS |
| `tests/test_health.py` | `test_resolve_safe_audio_path_blocks_traversal` | 相対パス解決が正常パスを許可し `../../.env` を拒否すること | PASS |
| `tests/test_database.py` | `test_build_template_db_creates_seeded_single_file_db` | `template.db` が WAL なしの単一ファイルで生成され、シードとWAV解析値が正確に入ること | PASS |
| `tests/test_database.py` | `test_sqlite_constraints_and_version_allocation` | 部分ユニーク制約・外部キー制約・`version_no` 採番（`4`）が正しく機能すること | PASS |
| `tests/test_database.py` | `test_lifespan_bootstraps_runtime_db_and_preserves_changes` | 起動時自動コピー、既存データ保護、`reset_runtime_db` による初期化を検証 | PASS |
| `tests/test_ai_services_and_generations.py` | `test_ai_services_crud_ssrf_and_health` | AIサービスCRUD、SSRF拒否（`400`）、既定保護（`409`）、`GEMINI_API_KEY` 非漏洩ヘルスチェック | PASS |
| `tests/test_ai_services_and_generations.py` | `test_async_generation_flow_and_audio_range_streaming` | 非同期生成（`202`→`succeeded`）、メタデータ更新、`Range: bytes=0-1023`（`206`）、`[fail]` 失敗遷移、`422` モード検証、Projects/Logs/Storage Read API | PASS |

---

## 6. 今週のコミット履歴（`be-v01`）

| コミット | メッセージ | 変更規模 |
| --- | --- | --- |
| `dd87956` | `スキーマの作成` | 1 file (+151) |
| `a00791a` | `Merge branch 'BE_Iimen01' into be-v01` | 22 files (+1903 / -119) |
| `091b4ae` | `Git除外ルールの整備とひな形構築` | 16 files (+780 / -3) |
| `f38705a` | `SQLite データベース実装 & template.db 生成` | 9 files (+855 / -96) ※`template.db` 128 KB 含む |
| `d275102` | `Implement API Backend for AI Service` | 15 files (+1858 / -8) |
| `1c06d65` | `docs(be): add detailed English README for FastAPI + SQLite backend` | 2 files (+293 / -97) |

---

## 7. 次週以降の課題・アクションプラン

1. **最新コミット（`1c06d65`）の GitHub 反映**: `git push origin be-v01` を実行し、英語 `BE/readme.md` をリモートへ反映する。
2. **フロントエンド（Next.js）との実接続**:
   - `FE/next.config.ts` に `rewrites()` を追加し、`/api/*` を FastAPI (`http://127.0.0.1:8000`) へプロキシ接続する。
   - `AIServiceManager.tsx` と `StudioApp.tsx` の `localStorage` / `setTimeout` 仮処理を BE API 呼び出し・ポーリングへ切り替える。
3. **実AIプロバイダの実機動作検証**:
   - Ubuntu/GPU 環境で ACE-Step 1.5 (`127.0.0.1:8001`) を起動し、`AceStepProvider` 経由での実WAV生成・波形表示・再生を確認する。
   - `GEMINI_API_KEY` を設定して `GeminiLyriaProvider` の実生成および尺（30秒出力 vs UI最大10秒指定）の調整方針を確認する。
4. **残りの書き込み系 API の拡張**:
   - プロジェクト作成・更新（`POST / PATCH /api/projects`）、トラック・クリップ編集 CRUD、Storage のアップロード・リネーム・削除・ZIPダウンロード API を段階的に追加する。
