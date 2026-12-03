# MugeStudio フロントエンド・バックエンド接続テスト結果レポート（チーム共有版）

- **実施日**: 2026-12-03
- **対象ブランチ / コミット**: `connect/fe-be`（`f17aa54 connect FE to BE`）
- **基本方針**: 本テストでは**ソースコードおよび設定ファイルの変更を一切行わず**、現状の接続品質・不具合箇所・未接続範囲を客観的に記録し、今後の修正・開発計画をチームへ共有することを目的とする。

---

## 1. テスト体制（複数名体制）

| 役割 | 担当 | 担当範囲・実施内容 |
| --- | --- | --- |
| **テストリーダー** | Leader | テスト計画・チェック項目表の設計、稼働中FE/BEへの実プローブ、各テスター結果の突合、優先度整理および今後の対応計画の策定 |
| **テスターA** | API・CORS・契約テスト担当 | 独立ポート（`127.0.0.1:8011`）・一時SQLite DB環境でBE全17エンドポイントの実HTTP疎通、CORS（`localhost:3000` / `127.0.0.1:3000`）、SSRF対策、非同期生成、HTTP `Range` 音声配信、異常系（`400`/`409`/`422`）を検証 |
| **テスターB** | 品質基盤・疎通再現担当 | FE TypeScript型チェック（`npm run typecheck`）、BE自動テスト（`pytest`）、および隔離BE環境（`127.0.0.1:18765`）での主要エンドポイント疎通・CORS不整合再現を検証 |
| **テスターC** | コード契約・設定・開発スクリプト監査担当 | `connect/fe-be` ブランチの全FE/BEコード・型定義・環境変数ファイル・`scripts/dev*.sh`・`README.md` を精査し、要修正箇所をファイル・行番号単位で特定 |

---

## 2. テスト実施方法

### 2-1. 対象環境・起動コマンド
- **バックエンド (FastAPI + SQLite)**
  - ディレクトリ: `BE/`
  - 起動コマンド: `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000`
  - 疎通確認先: `http://127.0.0.1:8000/api/health`
- **フロントエンド (Next.js 15)**
  - ディレクトリ: `FE/`
  - 起動コマンド: `npm run dev`（`http://localhost:3000`）
  - 接続先設定: `FE/.env.local` 未設定時は `FE/src/lib/api/endpoints.ts:2` の既定値 `http://127.0.0.1:8000` を使用

### 2-2. 検証手順
1. **BE単体・API契約・CORS実機検証（テスターA）**: 既存DBを汚さない一時DB・独立ポート（`8011`）でBEを起動し、Python (`httpx`) スクリプトで全17エンドポイント・CORSプリフライト・SSRF・非同期生成・HTTP `Range`（`206 Partial Content`）・異常系を実測。
2. **ビルド品質・自動テスト・疎通検証（テスターB）**: `npm run typecheck` および `uv run pytest -v` を実行し、あわせて独立ポート（`18765`）で主要API 8種およびCORSプリフライトをクロスチェック。
3. **FE↔BEコード契約・起動スクリプト監査（テスターC）**: FEの `client.ts` / `endpoints.ts` / `AIServiceManager.tsx` / `StudioApp.tsx` / `use-studio-data.ts` / `next.config.ts` / `scripts/dev*.sh` と BE実装を突き合わせ、変更が必要な箇所を行番号付きで抽出。
4. **リーダー集約**: ソースコード無変更を確認のうえ、全24項目（T-01〜T-24）の結果と今後の対応方針を取りまとめ。

### 2-3. 判定基準
- **PASS**: 期待通りに動作・接続されており、変更不要。
- **FAIL（要修正）**: 実機エラー（`404`/`422`/CORS拒否/型エラー）、契約不一致による誤動作、OS間スクリプト破綻、またはBE未接続（`localStorage`/静的seed固定）が確認され、修正が必要。
- **WARN（要確認・改善推奨）**: 正常系は動作するが、設定乖離・エラー握りつぶし等により障害を誘発するため改善が推奨される。

---

## 3. テストチェック項目表（再テスト最終結果）

### 3-1. 品質基盤・環境・プロキシ・CORS・起動スクリプト

| ID | カテゴリ | 確認項目 | 担当 | 期待結果 | 結果 | 変更が必要な箇所（ファイル・行・内容） |
| --- | --- | --- | --- | --- | --- | --- |
| **T-01** | ヘルスチェック | BE `GET /health` および `GET /api/health` が稼働応答を返す | テスターA / B | HTTP `200`、`{"data": {"status": "ok", ...}}` | **PASS** | 変更不要（両エンドポイント `200 OK`、Python 3.12.15 / SQLite 3.53.1 を返却）。※FE `studioApi.getHealth` (`FE/src/lib/api/client.ts:78`) は現在未呼出。 |
| **T-02** | CORS（`localhost`） | `Origin: http://localhost:3000` からの `OPTIONS` / `GET` 等が許可される | テスターA / B | `Access-Control-Allow-Origin: http://localhost:3000` | **PASS** | 変更不要（`OPTIONS`/`GET` とも `200 OK`、許可メソッド・Expose-Headers 正常）。 |
| **T-03** | CORS（`127.0.0.1`） | `Origin: http://127.0.0.1:3000` からアクセスした場合のCORS挙動 | テスターA / B / C | 許可されること | **FAIL（要修正）** | 実測で `OPTIONS` が **`400 Disallowed CORS origin`**、`GET` に許可ヘッダなし。<br>• `BE/app/config.py:24, 51`: 単一文字列 `cors_origin` → カンマ区切り複数オリジン（`http://localhost:3000,http://127.0.0.1:3000` 等）対応へ変更。<br>• `BE/app/main.py:47-59`: `allow_origins` へリスト渡しに変更。<br>• `BE/.env.example:4`: 複数オリジン形式へ更新。 |
| **T-04** | FE→BEプロキシ & 相対音声URL | `/api/*` のプロキシ有無および相対パス音声URL（`/api/storage/files/{id}/content`）の解決 | リーダー / テスターC | 404にならずBEへ到達すること | **FAIL（要修正）** | `FE/next.config.ts:3-5` に `rewrites` がなく、BE返却の相対パスがFEオリジンに向くと **`404`**。<br>• `FE/src/lib/api/endpoints.ts:5-9`: `/api/` で始まるパスのみ `API_BASE_URL` を付与するヘルパー（`resolveMediaUrl` 等）を追加（`/demo-audio/*.wav` や `data:` を壊さないため）。<br>• `FE/src/lib/components/StudioApp.tsx:505, 605, 609, 631`, `FE/src/lib/storage/files.ts:48-49`: 生の `audioUrl` 参照箇所にURL解決を適用。<br>• （プロキシ方式を採る場合）`FE/next.config.ts:3-5` に `rewrites()` 追加（T-22 のデモRoute削除が前提）。 |
| **T-05** | 環境設定整合性 | `FE/.env.example` / `BE/.env.example` / `BE/app/config.py` の既定値整合性 | テスターB / C | 設定例とコード既定値が一致 | **WARN（要確認）** | • `BE/.env.example:8` は `MUGE_AUDIO_DIR=./storage` だが、`BE/app/config.py:34-37` の既定値は `./data/audio`（`.env` コピー有無で保存先が変わる）→ どちらか一方（推奨: `./data/audio`）へ統一。<br>• `FE/.env.example:2`（`127.0.0.1`）と `BE/.env.example:4`（`localhost`）の表記不統一。 |
| **T-23** | ビルド・テスト品質 | FE TypeScript型チェック (`npm run typecheck`) および BE自動テスト (`pytest`) | テスターB | 両方エラー0件でパス | **FAIL（要修正）** | • **BE `pytest`**: **PASS**（`8 passed, 0 failed` in 1.70s）。<br>• **FE `typecheck`**: **FAIL（6件の型エラー）**:<br>  - `FE/src/lib/components/StudioApp.tsx:896` (`TS2345`, `TS7006`): `setPrompt((current) => ...)` に関数アップデータ・暗黙 `any` エラー。<br>  - `FE/src/lib/components/StudioApp.tsx:1210` (`TS2322`): `Uint8Array<ArrayBufferLike>` が `BlobPart` 非互換。<br>  - `FE/src/lib/storage/files.ts:115` (`TS2322` ×3): `new Blob([...])` の `Uint8Array<ArrayBufferLike>` が `BlobPart` 非互換。 |
| **T-24** | 開発起動スクリプト | `scripts/dev.sh`, `dev-be.sh`, `dev-fe.sh` のクロスプラットフォーム動作性 | テスターC | Windows / macOS / Linux で正常起動・停止できる | **FAIL（要修正）** | • `scripts/dev.sh`, `dev-be.sh`, `dev-fe.sh`: 改行コードが **CRLF** かつ git モード `100644`（実行権限なし）のため macOS/Linux/WSL で `Permission denied` / `bad interpreter` 発生 → **LF統一 + `chmod +x`（`100755`）**。<br>• `scripts/dev-be.sh:21-22`: `.venv/bin/uvicorn` 固定（Windows `.venv/Scripts/uvicorn.exe` 非対応）＆ L9-15 で `BE/.env` の `HOST`/`PORT` が反映されない。<br>• `scripts/dev.sh:10-14`: `kill "$pid"` のみで子プロセス（`uvicorn --reload` / `next dev`）が残留しポート占有しやすい。 |

### 3-2. AI Services 管理 (`/ai-services` ↔ `/api/ai-services`)

| ID | カテゴリ | 確認項目 | 担当 | 期待結果 | 結果 | 変更が必要な箇所（ファイル・行・内容） |
| --- | --- | --- | --- | --- | --- | --- |
| **T-06** | AI一覧取得 | 初回マウント時に `GET /api/ai-services` でBEシード3件を取得・表示 | テスターA / C | `200 OK`、3サービスが同期される | **PASS** | 変更不要（BE `200 OK`・3件、FE `StudioApp.tsx:211` 正常接続）。※オフライン時の `.catch(() => {})` (`StudioApp.tsx:222-224`) は通知追加を検討。 |
| **T-07** | AI新規作成 | `POST /api/ai-services` (`201`) でDB永続化 | テスターA / C | `201 Created`、400エラー時は適切に通知 | **WARN（要確認）** | BEは `201 Created` で正常。FE `FE/src/lib/components/AIServiceManager.tsx:47-62` がBEの `400`（`INVALID_BASE_URL`/`SSRF_BLOCKED`）も `catch` して仮ID `ai-${Date.now()}` でローカル追加してしまう → 4xx業務エラー時は追加中止・エラー表示へ変更。 |
| **T-08** | AI更新・既定切替 | `PATCH /api/ai-services/{id}` (`200`)、既定無効化は `409` 保護 | テスターA / C | `200` / `409` がUIに正確反映 | **FAIL（要修正）** | BEは `200 OK`・既定無効化 `409 CANNOT_DISABLE_DEFAULT` とも正常。FE `FE/src/lib/components/AIServiceManager.tsx:41-44, 70-75, 86-89` がBEエラーを `catch` で握りつぶし、ローカルstateを更新して成功トーストを出してしまう → エラー時は更新中止・エラー通知へ修正。 |
| **T-09** | AI削除 | `DELETE /api/ai-services/{id}` (`200`)、既定/最後の1件は `409` 保護 | テスターA / C | `200` / `409` がUIに正確反映 | **FAIL（要修正）** | BEは `200 OK`・既定削除 `409 DEFAULT_SERVICE_PROTECTED` とも正常。FE `FE/src/lib/components/AIServiceManager.tsx:96-100` が `409`（`SERVICE_IN_USE` 等）を握りつぶしUIから削除してしまう → `409` 時は削除せずエラー表示へ修正。 |
| **T-10** | AI疎通確認 | `POST /api/ai-services/{id}/health` の結果がUIに正しく反映される | テスターA / C | BEレスポンスとFE型が一致し、Online/メッセージが正しく表示される | **FAIL（要修正・重大）** | **契約キー不一致を実測確認**: BE (`BE/app/routers/ai_services.py:354-361`) は `{"data": {"service", "online": true, "latencyMs": 1, "message": "..."}}` を返却するが、FEは `ok`/`detail` を参照しているため**接続成功時でも常に `"is unreachable"` と誤表示される**。<br>• `FE/src/lib/api/client.ts:111-115`: 戻り値型を `{ service: AIService; online: boolean; latencyMs?: number | null; message?: string }` に修正。<br>• `FE/src/lib/components/AIServiceManager.tsx:110-112`: `result.ok` → `result.online`、`result.detail` → `result.message` に修正（L142, L156の旧プロトタイプ説明文も更新）。 |
| **T-11** | SSRF・秘密鍵保護 | 不正URL拒否（`400`）および `hasSecret` のみ返却 | テスターA | `400` 拒否、生シークレット非漏洩 | **PASS** | 変更不要（SSRF 4パターン全て `400` 拒否、環境変数設定済み `secretRef` でも `hasSecret: true` のみで値漏洩なしを確認）。 |

### 3-3. 音楽生成フロー (`/workspace/[projectId]/generation` ↔ `/api/generations`)

| ID | カテゴリ | 確認項目 | 担当 | 期待結果 | 結果 | 変更が必要な箇所（ファイル・行・内容） |
| --- | --- | --- | --- | --- | --- | --- |
| **T-12** | 非同期生成・ポーリング | `POST /api/projects/{id}/generations` (`202`) → `GET /api/generations/{genId}` → `succeeded` | テスターA / C | バリデーション不整合や誤フォールバックなくBEで完了 | **FAIL（要修正・重大）** | BE単体の `202`→`succeeded` は正常。FE↔BE間に以下の重大不整合あり：<br>1. **`durationSeconds` 小数送信で `422`（実機再現済み）**: FE UI (`StudioApp.tsx:882`) が `step="0.5"`（上限10s）を許可する一方、BE (`BE/app/routers/generations.py:30, 47`) は `int`（1..30）必須 → 整数統一（`step="1"` / `Math.round`）と上限仕様統一が必要。<br>2. **202レスポンス型の不一致**: BE (`generations.py:218-229`) は7項目のみ返すが、FE (`client.ts:117-121`) は全項目必須の `GenerationRecord` 型を宣言 → 202専用の `StartGenerationResponse` 型へ分離。<br>3. **業務エラー時の誤フォールバック**: `StudioApp.tsx:365-380` が `400`/`404`/`422` も全てオフライン扱いにしてローカルデモ生成を成功扱いにしてしまう → ネットワーク障害とHTTP業務エラーを分離。 |
| **T-13** | 生成音声再生（`Range`） | `result.audioUrl` の通常再生・HTTP `Range` シーク再生 | テスターA / B / C | BE `200`/`206`、FE再生・ダウンロードでも404にならない | **FAIL（要修正）** | BE (`GET /api/storage/files/asset-demo-piano/content`) は通常 `200` (352,844 bytes)・`Range: bytes=0-1023` で **`206 Partial Content`** 正常。ただし FE は `StudioApp.tsx:338` のみ `resolveApiUrl` しており、プレビュー・Editor・Storageダウンロード (`StudioApp.tsx:505, 609`, `FE/src/lib/storage/files.ts:48-49`) で未解決相対パスが404になる（T-04と同一原因）。 |
| **T-14** | 生成メタデータ編集 | `PATCH /api/generations/{genId}` (`200`) でクリップ名・プロンプト保存 | テスターA / C | `200 OK`、失敗時はエラー通知 | **WARN（要確認）** | BE `PATCH` (`200 OK`) は正常。FE `StudioApp.tsx:395-397` が `.catch(() => {})` でエラーを握りつぶし無条件で成功トーストを出す → `await` ＋エラー通知へ修正。 |
| **T-15** | 異常系・キャンセル | `[fail]`→`failed`、非対応モード `422`、`POST /api/generations/{id}/cancel` | テスターA / C | BE異常系・キャンセルがFEと正しく連携 | **FAIL（要修正）** | BE単体の `[fail]`→`failed`、`mode="reference"`→`422`、`/cancel`→`200 canceled` は全て正常。FE側では `cancelGeneration` (`client.ts:134-137`) が未呼出（UIにCancelボタンなし）、また `mode="reference"`/`"hum"` (`StudioApp.tsx:895-911`) で生成ボタン押下が可能で `422` → 誤フォールバックが発生する。 |
| **T-16** | 生成履歴復元 | リロード後に `GET /api/projects/{id}/generations` でBE履歴を復元 | テスターC | BEの生成履歴がUIへ同期される | **FAIL（要修正）** | `listProjectGenerations` (`FE/src/lib/api/client.ts:124-125`) がFE全体で**未呼出**。`localStorage` のみに依存しているためBE永続化履歴が復元されない。 |

### 3-4. Projects・Storage・Logs・Editor 接続状況

| ID | カテゴリ | 確認項目 | 担当 | 期待結果 | 結果 | 変更が必要な箇所（ファイル・行・内容） |
| --- | --- | --- | --- | --- | --- | --- |
| **T-17** | Projects 取得 | `GET /api/projects`・`GET /api/projects/{id}` のBE接続 | テスターA / B / C | BEのSQLiteデータが表示される | **FAIL（要修正）** | BE (`200 OK`) は正常だが、FE (`FE/src/lib/hooks/use-studio-data.ts:10`) が `localStorage` + `seed.ts` 固定で `studioApi.getProjects`/`getProject` (`client.ts:79-80`) 未呼出。`README.md:156-158` の記載とも乖離。 |
| **T-18** | Projects 作成・更新 | プロジェクト作成・メタデータ保存のBE接続 | テスターC | `POST / PATCH /api/projects` で永続化 | **FAIL（要修正）** | • **BE未実装**: `BE/app/routers/projects.py` に `POST /api/projects`・`PATCH /api/projects/{projectId}`・`DELETE` を追加。<br>• **FE未接続**: `StudioApp.tsx:443-447, 477-488` がローカルstateのみ（新規作成したプロジェクトで生成するとBEで `404 PROJECT_NOT_FOUND` になる）。 |
| **T-19** | Storage 取得・操作 | `/storage` の `GET /api/storage` およびCRUDのBE接続 | テスターA / B / C | BE Storage APIと接続されていること | **FAIL（要修正）** | • **読込未接続**: BE `GET /api/storage` (`200 OK`, 4件) は正常だが `use-studio-data.ts:17` で `studioApi.getStorageItems` 未呼出。<br>• **書込未実装**: `BE/app/routers/storage.py` にフォルダ作成 (`POST /api/storage/folders`)・ファイルアップロード (`POST /api/storage/files`)・リネーム (`PATCH /api/storage/items/{itemId}`)・削除 (`DELETE /api/storage/items/{itemId}`)・ダウンロード (`GET /api/storage/items/{itemId}/download`) が未実装。 |
| **T-20** | Logs 取得 | Project の Logs タブで `GET /api/projects/{id}/logs` をBEから取得 | テスターA / B / C | BEの `project_logs` が表示される | **FAIL（要修正）** | BE (`200 OK`、生成ログもDB記録済み) は正常だが、`use-studio-data.ts:20`, `StudioApp.tsx:204-206, 448` で `studioApi.getProjectLogs` 未呼出。 |
| **T-21** | Editor トラック/クリップ | トラック・クリップ編集および Export mix のBE接続 | テスターC | BE APIで永続化されること | **FAIL（要修正）** | • **BE未実装**: `/api/projects/{projectId}/tracks`, `/clips`, `/exports` のルーター自体が未作成。<br>• **FE未接続**: `StudioApp.tsx:254-274, 452-476, 763` は全て `localStorage` またはトーストのみ。 |
| **T-22** | Next.js デモRoute競合 | `FE/src/app/api/**/route.ts` 4ファイルの残存による競合リスク | テスターB / C | BE接続方針と競合しないこと | **FAIL（要修正）** | 以下の静的モックRouteが残存しており、BEとはレスポンス形式（`updatedAt`・`projectId` 等）が乖離。`next.config.ts` の `rewrites` より優先されるため削除またはBEプロキシ化が必要：<br>• `FE/src/app/api/projects/route.ts`<br>• `FE/src/app/api/projects/[projectId]/route.ts`<br>• `FE/src/app/api/projects/[projectId]/logs/route.ts`<br>• `FE/src/app/api/storage/route.ts` |

---

## 4. テスト結果サマリー

- **全 24 項目**: **PASS: 4件**（T-01, T-02, T-06, T-11） / **WARN: 3件**（T-05, T-07, T-14） / **FAIL（要修正）: 17件**（T-03, T-04, T-08, T-09, T-10, T-12, T-13, T-15, T-16, T-17, T-18, T-19, T-20, T-21, T-22, T-23, T-24）
- **現状の総評**:
  - **バックエンド単体**は既実装の17エンドポイントおよび `pytest` 8件すべてが正常稼働しており基盤は安定している（唯一の環境課題は `CORS_ORIGIN` の単一オリジン制限）。
  - **フロントエンド↔バックエンド接続層**には、既に接続済みの `ai-services` / `generations` 領域における**契約バグ（P0）**と、ビルド・開発体験を阻害する**TypeScript型エラー・起動スクリプトのOS互換問題**が残存している。

---

## 5. 今後の対応（アクションプラン）

チームでの作業衝突を防ぎつつ最短で実運用可能な状態へ持っていくため、以下の **3フェーズ** で段階的に対応することを推奨します。

### Phase 1: 既接続機能のバグ修正と開発基盤の安定化（最優先・`connect/fe-be` ブランチで即時対応）
既存のAIサービス管理・音楽生成フローを確実に動作させ、CI/チーム全員の開発環境を壊さない状態にする。

1. **FE/BE 契約バグの解消（担当: FE + BE）**
   - **T-10**: `FE/src/lib/api/client.ts` / `AIServiceManager.tsx` を `online` / `message` 参照へ修正。
   - **T-12**: `StudioApp.tsx:882` の `durationSeconds` を整数入力（`step="1"`）へ統一し、`StartGenerationResponse` 型を分離。
   - **T-04 / T-13**: `FE/src/lib/api/endpoints.ts` に `/api/` 専用URL解決ヘルパーを追加し、`AudioPreviewButton`・`EditorView`・`files.ts` へ統一適用。
   - **T-07〜T-09 / T-12 / T-14**: `AIServiceManager.tsx` と `StudioApp.tsx` で「ネットワーク到達不可」と「BE 4xx/5xx 業務エラー」を分離し、400/404/409/422 時のエラー握りつぶし・デモ誤フォールバックを撤廃。
2. **CORS・環境設定・品質エラーの解消（担当: BE + FE）**
   - **T-03**: `BE/app/config.py` / `main.py` をカンマ区切り複数オリジン（`http://localhost:3000,http://127.0.0.1:3000`）対応へ拡張。
   - **T-05**: `BE/.env.example` の `MUGE_AUDIO_DIR` を `./data/audio` へ統一。
   - **T-23**: `FE` の `npm run typecheck` エラー6件（`StudioApp.tsx:896, 1210`、`files.ts:115`）を解消し、PRマージ前に `typecheck` + `pytest` を必須化。
   - **T-24**: `scripts/dev*.sh` を LF改行 + 実行権限（`100755`）付与、Windows `.venv/Scripts/uvicorn.exe` 対応、およびプロセスツリー終了へ改善（または Windows 用 `dev.ps1` を併設）。

- **Phase 1 完了条件**: `npm run typecheck`（0 errors）、`pytest`（全パス）、ブラウザ上で AIサービスCRUD・疎通チェック・Prompt音楽生成・音声再生/シーク・エラー表示がすべてBE実接続で正常動作すること。

### Phase 2: 既実装BE Read/Cancel APIのFE接続とデモルート整理（短期）
BEに既に実装済みのエンドポイントをFEへつなぎ込み、`localStorage` 依存と旧デモ実装を解消する。

1. **Read / Cancel API のFE接続（T-15, T-16, T-17, T-19, T-20）**
   - `FE/src/lib/hooks/use-studio-data.ts` と `StudioApp.tsx` を改修し、`getProjects`・`getStorageItems`・`getProjectLogs`・`listProjectGenerations` を初期表示／プロジェクト切替時にBEから取得するよう切替。
   - `GenerateView` に進行中ジョブの Cancel ボタンを追加し、`studioApi.cancelGeneration()` を接続。
   - 未実装の `reference` / `hum` モードはUI上で明示的に無効化（または「Coming soon」表示）し、誤って `422` を踏まないようガード。
2. **旧デモルートとドキュメントの整理（T-22）**
   - `FE/src/app/api/**/route.ts` 4ファイルを削除（または `next.config.ts` の `rewrites` 構成と合わせて整理）。
   - `README.md` の接続済みAPI一覧を実装実態に合わせて更新。

- **Phase 2 完了条件**: ページリロード後も BE (SQLite) から Projects / Generations / Storage / Logs が一貫して復元され、デモRouteへの誤フォールバックが存在しないこと。

### Phase 3: 未実装の書き込み系API拡張と実AIプロバイダ結合テスト（中長期）
MugeStudio全体を完全なフルスタック構成へ仕上げる。

1. **BE書き込み系APIの段階的実装とFE接続（T-18, T-19, T-21）**
   - **Projects**: `POST /api/projects`、`PATCH /api/projects/{projectId}`、`DELETE /api/projects/{projectId}`
   - **Storage**: `POST /api/storage/folders`、`POST /api/storage/files`（multipartアップロード）、`PATCH / DELETE /api/storage/items/{itemId}`、`GET /api/storage/items/{itemId}/download`（ZIP対応）
   - **Editor**: `/api/projects/{projectId}/tracks`、`/clips`（作成・移動・音量/Fade・複製・削除）、`/exports`（ミックスダウン）
   - **Generation拡張**: `reference`（参照音声アップロード）および `humming`（録音送信）モードのBE/FE連携
2. **実AIプロバイダE2E検証**
   - GPU環境での **ACE-Step 1.5** (`127.0.0.1:8001`) および `GEMINI_API_KEY` 設定下での **Gemini Lyria** による実音声生成・波形表示・HTTP `Range` 再生の結合テストを実施。
   - Chromeリモートデバッグ有効環境または Playwright 等による自動ブラウザE2Eテストを整備し、継続的に回帰検証できる体制を構築。
