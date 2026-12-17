# MugeStudio システムテスト結果報告書（Testing system from FE 1 - Sprint8）

- **実施日**: 2026-12-14
- **対象タスク**: Testing system from FE 1 - Sprint8
- **対象ブランチ / コミット**: `connect/fe-be`（HEAD: `b6073b7 feat(ai-services): store cloud AI API keys in local DB instead of .env`）
- **総合判定**: **CONDITIONAL PASS（条件付き合格）**
  - BE 単体（`pytest` 24/24・実機 HTTP 57/57）、FE ビルド/型チェック、FE 全10ルート SSR & `/api/*` プロキシ疎通（17/17）、Issue #4 無限ループ修正、Cloud API Key DB 保存はすべて **PASS**。
  - 一方、FE↔BE 実操作契約（特に Editor の生成クリップ連携・アセット指定・新規プロジェクト初期トラック等）に **P1 課題 6 件** が検出されたため、リリース前の P1 解消を推奨する。
- **基本方針**: 本テストでは**ソースコード・設定ファイル・既存 `BE/data/mugestudio.db` を一切変更せず**、一時 DB・独立ポート環境での実機検証およびコード契約監査を実施した。複数名の QA チームで分担検証し、相互レビュー（Round 1 / Round 2）を経て本文書を取りまとめた。

---

## 1. エグゼクティブサマリー

前回接続テスト（[fe_be_connection_test_report.md](./fe_be_connection_test_report.md) / 2026-12-03, `f17aa54`）から Sprint8（`b6073b7`）にかけての品質改善状況は以下の通りである。

| 指標 | 前回 (2026-12-03) | 今回 (2026-12-14) | 推移・評価 |
| --- | --- | --- | --- |
| **FE TypeScript 型チェック (`npm run typecheck`)** | FAIL（6件エラー） | **PASS（0件）** | 完全解消 |
| **FE 本番ビルド (`npm run build`)** | 未計測 | **PASS（9/9ルート生成・警告0）** | 良好 |
| **BE 自動テスト (`uv run pytest -v`)** | PASS（8件） | **PASS（24件 / 0 failed）** | テスト大幅拡充・全件合格 |
| **BE 実機 HTTP API 検証** | 17 EP 検証 | **PASS（57 / 57項目）** | CRUD・CORS・SSRF・API Key・Range 206 全合格 |
| **FE SSR & `/api/*` プロキシ実機検証** | 未計測 | **PASS（17 / 17項目）** | 全10ルート200 OK・プロキシ7項目合格 |
| **実ブラウザ E2E テスト** | 未実施 | **SKIPPED（環境制約）** | Chrome リモートデバッグ未有効（`DevToolsActivePort` 未検出） |
| **回帰チェック項目（T-01〜T-24）** | PASS: 4 / WARN: 3 / FAIL: 17 | **PASS: 19 / WARN: 3 / FAIL: 2** | FAIL 17件 → **2件（T-14, T-21）**へ大幅改善 |
| **残存課題（チーム合意版）** | P0/P1 多数 | **P0: 0件 / P1: 6件 / P2: 12件** | BE基盤は安定、FE-BE Editor連携中心にP1残存 |

---

## 2. テスト体制と相互レビュープロセス

本テストは以下の 5 役割によるチーム体制で実施し、各担当の検証結果を Senior QA Reviewer が実ソースコードと突合してクロスレビューした。

| 役割 | 担当 | 担当範囲・実施内容 |
| --- | --- | --- |
| **Test Lead** | Coordinator | テスト範囲設計、全担当の結果集約、最終報告書の執筆・レビュー反映 |
| **QA Engineer A** | FE 品質基盤・UI/API 契約監査 | `npm run typecheck` / `npm run build` 実行、T-03〜T-24 の FE/設定/スクリプト回帰監査、Sprint8 変更点（Issue #4 / API Key UI / Editor / Storage / Projects）のコード精査 |
| **QA Engineer B** | BE テスト・FE↔BE 実機結合 | `uv run pytest -v` 実行、一時 DB・独立ポート（BE `18000`/`18001`, FE `13001`）での BE 全 API 57項目実機検証、FE 全10ルート SSR および `/api/*` プロキシ 7項目実機疎通 |
| **Browser E2E Tester** | 実ブラウザ E2E 検証 | 実 Chrome 経由での主要画面巡回・コンソール/ネットワークエラー確認を試行（Chrome リモートデバッグ未有効のため SKIPPED を記録） |
| **Senior QA Reviewer** | 相互レビュー・独自検証 | A/B の全指摘を実コードでクロスチェック、重要度の妥当性調整、A/B 両者が見落とした潜在バグ 6 件（P1: 2件, P2: 4件）を独自検出、最終報告書をサインオフレビュー |

---

## 3. 自動テスト・ビルド品質・実機疎通テスト結果

### 3-1. FE ビルド・静的品質チェック（担当: QA Engineer A）

| チェック項目 | コマンド (`FE/`) | 結果 | 詳細 |
| --- | --- | :---: | --- |
| TypeScript 型チェック | `npm run typecheck` (`tsc --noEmit`) | **PASS** | エラー 0 件（前回 T-23 の 6 件は全解消） |
| Next.js 本番ビルド | `npm run build` (Next.js 15.5.29) | **PASS** | Compiled in 38.5s / Linting & typecheck PASS / Static pages 9/9 生成 / 警告・エラー 0 件 |
| ワークツリー影響 | `git status --short` | **WARN** | ソース変更 0 件。ただし `FE/tsconfig.tsbuildinfo` が Git 追跡対象のままのため実行のみで差分発生（P2-5） |

- 生成ルート（Shared First Load JS: `103 kB`）:
  - Static (`○`): `/`, `/_not-found`, `/ai-services`, `/api-guide`, `/dashboard`, `/storage`, `/workspace`
  - Dynamic (`ƒ`): `/workspace/[projectId]`（`/metadata` へリダイレクト）, `/workspace/[projectId]/[tab]`（`metadata` / `generation` / `edit` / `logs`）

### 3-2. BE 自動テスト（担当: QA Engineer B）

- **実行コマンド**: `uv run pytest -v`（Python 3.12.15 / pytest 9.2.0 / `BE/`）
- **総合結果**: **24 passed, 0 failed, 1 warning**（実行時間: **18.93s**）
- **警告**: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`（1件、動作影響なし）

| テストファイル | ケース数 | 合否 | 主な検証対象 |
| --- | ---: | :---: | --- |
| `tests/test_ai_services_and_generations.py` | 3 | **PASS** | AI Services CRUD/SSRF/Health、既存 DB への `api_key` カラム自動マイグレーション、非同期生成 & Range 配信 |
| `tests/test_database.py` | 3 | **PASS** | `template.db` 生成、SQLite 制約・バージョン採番、lifespan ブートストラップ |
| `tests/test_editor.py` | 3 | **PASS** | Tracks CRUD、Clips CRUD/Duplicate/Asset 解決、Export & Logs |
| `tests/test_health.py` | 6 | **PASS** | Health、CORS (`localhost:3000` / `127.0.0.1:3000` / 環境変数複数オリジン)、404 エンベロープ、パストラバーサル防止 |
| `tests/test_projects.py` | 4 | **PASS** | Projects CRUD、スラッグ/ストレージ/ログ自動作成、バリデーション、404 |
| `tests/test_storage.py` | 5 | **PASS** | フォルダ作成、WAV アップロード & ストリーミング、リネーム/移動/名前ロック、再帰削除、単体/ZIP ダウンロード |

### 3-3. BE 実機 HTTP API フルテスト（担当: QA Engineer B）

- **環境**: 一時ディレクトリ（`MUGE_DATA_DIR` / `MUGE_AUDIO_DIR` / `MUGE_DB_PATH`）＋独立ポート `127.0.0.1:18000`（`MUGE_DUMMY_DELAY_SECONDS=0.5`）
- **総合結果**: **57 / 57 PASS（0 FAIL）**

| カテゴリ | 項目数 | 合否 | 主な実測内容 |
| --- | ---: | :---: | --- |
| **Health** | 2 | **PASS** | `GET /health`, `GET /api/health` とも `200 OK` (`status=ok`) |
| **CORS** | 6 | **PASS** | `http://localhost:3000`・`http://127.0.0.1:3000` とも `OPTIONS`/`GET` 許可、`http://evil.example.com` は `OPTIONS 400` & `ACAO` 非付与 |
| **AI Services** | 15 | **PASS** | CRUD (`201`/`200`)、既定無効化 `409 CANNOT_DISABLE_DEFAULT`、既定削除 `409 DEFAULT_SERVICE_PROTECTED`、SSRF 4パターン `400` 拒否、Health (`online: true, latencyMs: 1`)、**Cloud API Key write-only DB 保存**（`PATCH` 後 `hasSecret: true` かつレスポンス全文に生キー・`apiKey` キー非露出、`apiKey: ""` で `hasSecret: false`） |
| **Projects & Logs** | 6 | **PASS** | `GET`/`POST (201)`/`GET {id}`/`PATCH`/`DELETE (200 -> 404)`、Logs (`create`/`edit` 記録確認) |
| **Generations** | 8 | **PASS** | `POST (202 queued)` → ポーリング `succeeded`、`PATCH` 更新、`[fail]` → `failed` (`PROVIDER_ERROR`)、`mode="reference"` → `422 UNSUPPORTED_MODE`、小数 `durationSeconds: 8.5` → `422 VALIDATION_ERROR`、`POST /cancel` → `200 canceled` 維持、一覧取得 |
| **Storage** | 9 | **PASS** | 一覧、フォルダ作成 (`201`)、WAV multipart アップロード (`201`, 8044B)、リネーム (`200`)、単体 DL（バイト一致）、フォルダ ZIP DL (`application/zip`)、通常再生 (`200`)、**HTTP `Range: bytes=0-1023` (`206 Partial Content`, 1024B)**、再帰削除 (`deletedItemCount=2`) |
| **Editor** | 11 | **PASS** | Tracks CRUD、Clips CRUD & Duplicate (`201`)、`POST /exports` (`202 completed`, `clipCount=6`)、`GET /exports` は未実装仕様通り `405` |

### 3-4. FE 全10ルート SSR & `/api/*` プロキシ結合テスト（担当: QA Engineer B）

- **環境**: 一時 DB 付き BE (`127.0.0.1:18001`) ＋ FE (`npx next dev -H 127.0.0.1 -p 13001`, `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:18001`)
- **総合結果**: **17 / 17 PASS（0 FAIL）**

1. **FE 全10ルート SSR 疎通（10 / 10 PASS）**:
   - `/`, `/dashboard`, `/workspace`, `/workspace/midnight-in-kyoto/metadata`, `/workspace/midnight-in-kyoto/generation`, `/workspace/midnight-in-kyoto/edit`, `/workspace/midnight-in-kyoto/logs`, `/storage`, `/ai-services`, `/api-guide`
   - すべて HTTP `200 OK`、HTML 長 `24.4 KB〜53.4 KB`、Next.js ランタイムエラー表記なし。
2. **FE オリジン経由 `/api/*` プロキシ結合（7 / 7 PASS）**:
   - `GET /api/health` (`200`), `GET /api/projects` (`200`, 1件), `GET /api/ai-services` (`200`, 3件), `GET /api/storage` (`200`, 4件), `GET /api/projects/midnight-in-kyoto/logs` (`200`, 4件), `GET /api/projects/midnight-in-kyoto/generations` (`200`, 3件), `GET /api/storage/files/asset-demo-piano/content` (`Range: bytes=0-1023` → **`206 Partial Content`**, `1024 B`, `audio/wav`)。

> [!NOTE]
> Senior QA Reviewer による補足: 上記結合テストは「API 単体・SSR・Next.js rewrite プロキシ疎通」の正常性を証明するものである。実際のブラウザ操作における FE↔BE 間の ID 契約（生成クリップ ID・新規プロジェクト初期トラック・WebAudio 再生・`localStorage` 同期競合）は別レイヤーの課題であり、次章以降のコード契約監査・相互レビューで P1 課題を検出している。

### 3-5. 実ブラウザ E2E テスト（担当: Browser E2E Tester）

- **結果**: **SKIPPED（環境制約）**
- **理由**: 実行環境の Google Chrome でリモートデバッグが有効化されておらず、`DevToolsActivePort` ファイルが未検出（`ENOENT`）のためブラウザ接続不可。
- **代替検証と残リスク**:
  - HTTP レベルの SSR・`/api/*` プロキシ・BE 実機テスト、および FE 全画面のコード契約監査で主要リスクをカバー済み。
  - 未検証のブラウザ固有領域（Web Audio API `decodeAudioData` の実再生、ドラッグ＆ドロップ UI 操作感、ページリロード時の `localStorage` vs BE 同期挙動）については、Chrome リモートデバッグ有効環境または Playwright 導入による追加 E2E 検証を推奨する。

---

## 4. 前回接続テスト（T-01〜T-24）Sprint8 回帰検証マトリクス

| ID | カテゴリ | 前回 (12/03) | 今回 (12/14) | 検証根拠・現状サマリー |
| --- | --- | :---: | :---: | --- |
| **T-01** | ヘルスチェック | PASS | **PASS** | `/health`, `/api/health` とも `200 OK` 実測確認 |
| **T-02** | CORS (`localhost`) | PASS | **PASS** | `OPTIONS`/`GET` とも許可確認 |
| **T-03** | CORS (`127.0.0.1`) | FAIL | **PASS** | `BE/app/config.py:20-34, 50-63`, `BE/app/main.py:47-59` で複数オリジン対応済み・実機 `200 OK` 確認 |
| **T-04** | `/api` rewrite & URL 解決 | FAIL | **PASS** | `FE/next.config.ts:3-17` に `rewrites()` 追加、`endpoints.ts:11-16` の `resolveMediaUrl()` を全参照箇所へ適用済み |
| **T-05** | `.env.example` 整合性 | WARN | **WARN** | **未解消（P2-1）**: `BE/.env.example:8` (`./storage`) vs `BE/app/config.py:68-70` (`./data/audio`) の不一致が残存 |
| **T-06** | AI 一覧取得 | PASS | **PASS** | `StudioApp.tsx:632-649` 正常同期・実機確認 |
| **T-07** | AI 新規作成 | WARN | **PASS** | `AIServiceManager.tsx:58-76` で `ApiClientError` 時のローカル誤追加を防止済み |
| **T-08** | AI 更新・既定切替 | FAIL | **PASS** | `AIServiceManager.tsx:41-56, 80-114` で 409/4xx エラーを UI 通知し更新中止 |
| **T-09** | AI 削除 | FAIL | **PASS** | `AIServiceManager.tsx:115-130` で 409 (`DEFAULT_SERVICE_PROTECTED`) 時は削除中止 |
| **T-10** | AI 疎通確認 (`online`/`message`) | FAIL | **PASS** | `client.ts:349-358`, `AIServiceManager.tsx:136-165` で契約一致済み（※`catch` 内の `ApiClientError` 非判別は P2-3） |
| **T-11** | SSRF・秘密鍵保護 | PASS | **PASS** | SSRF 4パターン `400` 拒否、Cloud API Key write-only DB 保存 & 生キー非漏洩を実機確認 |
| **T-12** | 非同期生成・ポーリング | FAIL | **PASS** | `durationSeconds` 整数制約 (`1..30`, `step="1"`)、`StartGenerationResponse` 型分離、HTTP エラー時の誤フォールバック廃止を確認 |
| **T-13** | 生成音声再生 (`Range`) | FAIL | **PASS** | BE 直接および FE プロキシ経由とも `206 Partial Content` 確認、FE 全再生・DL 箇所に `resolveMediaUrl` 適用済み |
| **T-14** | 生成メタデータ編集 (`PATCH`) | WARN | **FAIL** | **未修正（P1-5）**: `StudioApp.tsx:1113-1129, 1705-1710` で `.catch(() => {})` がエラーを握りつぶし無条件で成功トーストを表示 |
| **T-15** | 異常系・キャンセル UI | FAIL | **PASS** | Cancel ボタン＋`cancelGeneration()`＋AbortController 実装済み、`reference`/`hum` は Coming soon ガード＋ボタン無効化済み |
| **T-16** | 生成履歴復元 | FAIL | **PASS** | `StudioApp.tsx:318-454, 594-605` で `listProjectGenerations()` による復元実装済み |
| **T-17** | Projects 取得 | FAIL | **PASS** | `use-studio-data.ts:101-113`, `StudioApp.tsx:551-568` で `getProjects`/`getProject` 同期済み |
| **T-18** | Projects 作成・更新・削除 | FAIL | **WARN** | `POST`/`PATCH` は FE↔BE 接続済み。ただし `deleteProject` の UI 未実装、かつ新規作成直後のトラック 0 本問題（P1-3）あり |
| **T-19** | Storage CRUD / Upload / ZIP | FAIL | **WARN** | 一覧・フォルダ作成・アップロード・リネーム・削除・単体/ZIP DL とも BE 接続済み。ただしクライアント専用フォルダ内アップロード 404（P2-4）や `"Demo storage"` 表記残存 |
| **T-20** | Logs 同期 | FAIL | **PASS** | `StudioApp.tsx:606-631` で `getProjectLogs()` を切替・生成・編集・Export 時に同期 |
| **T-21** | Editor トラック/クリップ/Export | FAIL | **FAIL** | API 自体は実装済みだが、生成クリップ編集 404（P1-1）・アセット未送信による音声すり替わり（P1-2）・PATCH 連射（P1-4）など実運用上の重大欠陥あり |
| **T-22** | Next.js デモ Route 残存 | FAIL | **PASS** | `FE/src/app/api/**/route.ts` 4 ファイル完全削除済み |
| **T-23** | ビルド・型チェック品質 | FAIL | **PASS** | `npm run typecheck` (0 errors) / `npm run build` (PASS) / `pytest` (24/24 PASS) |
| **T-24** | 起動スクリプト互換性 | FAIL | **PASS** | `scripts/dev*.sh` 3 ファイルとも LF 統一・`100755` 実行権限付与・Windows `.venv/Scripts/uvicorn.exe` 対応・プロセスツリー停止実装済み |

---

## 5. Sprint8 新規機能・重点変更の検証結果

| 対象コミット / 機能 | 判定 | 検証結果 |
| --- | :---: | --- |
| **`6e1f84f` Issue #4 無限 `setStorageItems` ループ修正** | **PASS** | `StudioApp.tsx:191-276, 318-454, 650-677` および `use-studio-data.ts:208-228` で内容不変時に同一参照を返すガードが適切に機能しており、無限ループは解消。 |
| **`b6073b7` Cloud AI API キーのローカル DB 保存** | **WARN** | DB 保存・`hasSecret` 返却・生キー非漏洩・`apiKey: ""` クリア・既存 DB マイグレーションはいずれも実機 **PASS**。ただし `custom` プロバイダ（`AceStepProvider`）が保存済み `api_key` を送信しない仕様漏れあり（**P1-6**）。 |
| **`481c4b5` Projects CRUD** | **WARN** | BE CRUD & ログ記録は全 PASS。FE の新規作成・メタデータ保存も接続済みだが、新規プロジェクト作成直後にトラック 0 本のまま Editor 遷移すると Import が 404 になる（**P1-3**）。 |
| **`d7f9d93` Storage CRUD / Upload / ZIP** | **PASS** (軽微WARN) | 単体/ZIP ダウンロード、WAV アップロード、Range 206 ストリーミングとも実機 PASS。ローカル専用フォルダ配下への操作ガード（P2-4）と削除時ファイル残置（P2-10）のみ残存。 |
| **`bc41a07` Editor Tracks / Clips / Exports** | **FAIL** | BE 単体 API は全 PASS だが、FE からのクリップ ID 連携・アセット指定・連続 PATCH 制御に P1 課題（P1-1, P1-2, P1-4）が残存。 |

---

## 6. 検出された課題一覧（重要度別・チーム合意版）

### P0（致命的・即時ブロッカー）
- **0 件**（サーバー起動不能・ビルド失敗・セキュリティ漏洩などの致命的障害はなし）

### P1（高・リリース前修正推奨：6 件）

| ID | 課題タイトル | 該当箇所（ファイル:行番号） | 再現条件・影響 | 推奨修正方針 |
| --- | --- | --- | --- | --- |
| **P1-1** | 生成クリップを Editor で編集・複製・削除すると `404 CLIP_NOT_FOUND` で失敗する（T-21） | `FE/src/lib/components/StudioApp.tsx:404, 588-590, 788-882, 974-980, 1056`<br>`BE/app/services/generation_runner.py:157-225`<br>`BE/app/routers/editor.py:488-502` | 生成完了または履歴復元されたクリップ（`gen-*`/`clip-*`）を Editor で移動・音量変更・Fade・複製・削除すると、BE `clips` テーブル未登録のため 404 が返り即ロールバックされる。空きトラック自動追加（`StudioApp.tsx:976-980`）も同様に 404。 | 生成完了時または Editor 配置時に `studioApi.createClip(..., { assetId })` で BE へ登録し BE 発行 ID を紐づける（または BE 生成完了時に自動登録する契約へ統一）。 |
| **P1-2** | Editor のサウンド追加・インポートで `assetId`/`fileId` 未送信＆ファイル未アップロード（T-21） | `FE/src/lib/components/StudioApp.tsx:760-786, 884-940, 2291`<br>`BE/app/routers/editor.py:170-237, 456` | Sound library からの D&D や Import モーダルで音を追加すると `assetId`/`fileId` が送られず、BE `_resolve_audio_asset` のフォールバックで別音声にすり替わる。Import モーダルの「Upload audio」も `uploadStorageFile` を呼ばずファイル名のみ送信。 | `StoredSound`/`Clip` に `assetId`（または `storageItemId`）を保持して `createClip` に渡す。Upload 時は先に `uploadStorageFile(file)` を実行してから `fileId` 指定で `createClip` を呼ぶ。 |
| **P1-3** | 新規プロジェクト作成直後はトラック 0 本のため Editor Import や生成トラック操作が `404` になる（※Reviewer 独自発見） | `BE/app/routers/projects.py:143-211`<br>`FE/src/lib/components/StudioApp.tsx:576-587, 885, 976-980` | 新規プロジェクトを作成して Editor で Import すると、`tracks` が空のためフォールバックの `trackId: "melody"` を送信し `404 TRACK_NOT_FOUND` で失敗する。生成時もローカル専用 `track-*` が作られ以降 404 になる。 | `POST /api/projects` 時に既定トラック（例: `Track 1`）を 1 本以上自動作成するか、FE で `tracks.length === 0` のときに先に `studioApi.createTrack()` を呼ぶ。 |
| **P1-4** | Editor のトリムドラッグ・クリップ音量・トラック音量操作で `PATCH` が毎フレーム連射される（T-21） | `FE/src/lib/components/StudioApp.tsx:1576-1583, 1633, 1663` | トリム端のドラッグ（`pointermove`）やクリップ/トラック音量スライダー（`onChange`）でデバウンスなく `PATCH` を連続送信するため、レスポンス逆転による値巻き戻り（レースコンディション）とサーバー負荷が発生。 | ドラッグ中はローカル state のみ更新し、`pointerup`（または 200〜300ms デバウンス）時に 1 回だけ `PATCH` 送信する。 |
| **P1-5** | 生成クリップのメタデータ編集 (`PATCH /api/generations/{id}`) で BE エラーが握りつぶされる（T-14 未修正） | `FE/src/lib/components/StudioApp.tsx:1113-1129, 1705-1710` | Inspector でメタデータ保存時、BE が 400/404/422/500 を返しても `.catch(() => {})` で握りつぶされ、無条件で「メタデータを保存しました」トーストが表示される。 | `updateGeneratedClip` を `async` 化し、`ApiClientError` 時はローカル state をロールバックして `showToast(err.message)` を表示する。 |
| **P1-6** | `custom` プロバイダ等で DB 保存した API キーがリクエストに送信されない（※Reviewer 独自発見） | `FE/src/lib/components/AIServiceManager.tsx:15-16`<br>`BE/app/providers/registry.py:13`<br>`BE/app/providers/ace_step.py:27-106` | `/ai-services` で `custom` や cloud `ace-step` に API キーを保存すると UI 上は「保存済み」となるが、`AceStepProvider` が `service.api_key` を一切参照しないため認証ヘッダが付与されない。 | `AceStepProvider` で `service.api_key` が存在する場合に `Authorization: Bearer ...` 等を付与するか、未対応プロバイダの UI 入力欄を制限・明示する。 |

### P2（中・軽微／次回スプリント・既知事項として管理：12 件）

| ID | 課題概要 | 該当箇所 | 備考・推奨対応 |
| --- | --- | --- | --- |
| **P2-1** | `BE/.env.example` (`./storage`) と `BE/app/config.py` (`./data/audio`) の `MUGE_AUDIO_DIR` 既定値不一致（T-05） | `BE/.env.example:8`, `BE/app/config.py:68-70` | どちらか一方へ統一 |
| **P2-2** | `AIServiceManager` で `dummy` サービス編集時 `<select>` に `dummy` 選択肢がなく `ACE-Step 1.5` に化ける | `FE/src/lib/components/AIServiceManager.tsx:29-32, 189` | `dummy` option 追加または変更不可化 |
| **P2-3** | `AIServiceManager.checkConnection` の `catch` が `ApiClientError` を区別せず直接 `fetch` へフォールバック | `FE/src/lib/components/AIServiceManager.tsx:147-161` | `instanceof ApiClientError` 分岐追加 |
| **P2-4** | Storage のクライアント専用フォルダ (`project-storage-*`) 内アップロード/フォルダ作成で BE `404` | `FE/src/lib/components/StudioApp.tsx:170, 2009-2016, 2041, 2190` | `isClientOnlyStorageItem` 時は `parentId: null` または事前作成 |
| **P2-5** | `FE/tsconfig.tsbuildinfo` が Git 追跡対象かつ `.gitignore` 未記載 | `FE/.gitignore:1-3`, `FE/tsconfig.json:15` | `.gitignore` に `*.tsbuildinfo` 追加 + `git rm --cached` |
| **P2-6** | `Modal` コンポーネントで `projects` 空配列時に `projects[0].name` でクラッシュ（※Reviewer により P1→P2 調整） | `FE/src/lib/components/StudioApp.tsx:2289` | `projects[0]?.name ?? ""` に修正（将来の削除 UI 追加前に予防対応） |
| **P2-7** | `/api-guide` (`catalog.ts`)・`FE/readme.md` の実装乖離、UI ハードコード・タイポ (`Song editation`)・デッドコード約175行残存 | `FE/src/lib/api/catalog.ts`, `FE/readme.md:24`, `StudioApp.tsx:1292, 1614, 1783-1932, 2225, 2269` | ドキュメント最新化・タイポ修正・未使用旧コンポーネント削除 |
| **P2-8** | `StudioApp.tsx` の `tracks/clips` 取得と `generations` 取得の並列 `useEffect` レース（※Reviewer 発見） | `FE/src/lib/components/StudioApp.tsx:569-605` | 取得順序を直列化または統合 effect 化 |
| **P2-9** | `POST /api/generations/{id}/cancel` で既に `succeeded` のジョブをキャンセルした返却に `result` が欠落（※Reviewer 発見） | `BE/app/routers/generations.py:363-364` | `asset` を取得して `serialize_generation(row, asset=asset)` で返却 |
| **P2-10** | Storage 削除時に `storage_items` 行のみ削除され、`audio_assets` と実ファイルが残置される（※Reviewer 発見） | `BE/app/routers/storage.py:436-473` | MVP 仕様なら既知制限として明記、本格運用時に GC/物理削除を実装 |
| **P2-11** | `next.config.ts` の `/api` rewrite と `endpoints.ts` のデフォルト直叩き (`127.0.0.1:8000`) の経路乖離（※Reviewer / B 発見） | `FE/next.config.ts:3-17`, `FE/src/lib/api/endpoints.ts:1-9` | 本番/開発の通信経路方針統一、`BACKEND_URL` フォールバック検討 |
| **P2-12** | BE `pytest` の `StarletteDeprecationWarning` 1件、および `deleteProject`/`deleteTrack` の UI 未接続・`GET /exports` 未実装 (405) | `BE/tests/`, `FE/src/lib/api/client.ts:154, 236`, `BE/app/routers/editor.py` | 次スプリントで順次対応 |

---

## 7. チーム相互レビュー履歴（Review Log）

本テストおよび報告書は、以下のチームレビューを経て合意・確定した。

### Round 1: 検証結果のクロスレビュー（QA Engineer A & B → Senior QA Reviewer）
1. **QA Engineer A 指摘の実コード裏付け**: 合意版 P1-1, P1-2, P1-4, P1-5 および P2-1〜P2-7 を実コードで事実確認。P1-4 にトラック音量スライダー（`StudioApp.tsx:1633`）の連射を追加特定。
2. **重要度調整**: A が当初 P1-5 とした `Modal` の `projects[0].name` クラッシュについて、現状は削除 UI 未実装かつ空配列時の初期データ保持ガード（`use-studio-data.ts:106`）があるため通常操作では非再現と判断し、**P1 → P2（P2-6）へ調整**することで合意。
3. **結合テスト解釈の明確化**: B の全項目 PASS（pytest 24/24, HTTP 57/57, SSR/プロキシ 17/17）と FE 実操作品質のギャップを明示し、ブラウザ E2E 未実施リスクを報告書に明記する方針で合意。
4. **独自検証による見落とし補完**: A/B 両者が見落としていた **P1-3（新規プロジェクト初期トラック 0 本による Import 404）**、**P1-6（`custom` プロバイダ API キー未送信）**、および **P2-8〜P2-11** を追加。

### Round 2: 最終報告書ドラフトのチームサインオフ
- **Senior QA Reviewer**: **APPROVE（サインオフ）** — Round 1 の全指摘反映、総合判定（`CONDITIONAL PASS`）、および全数値検算（T-01〜T-24: 19/3/2=24、pytest: 24、BE HTTP: 57、FE SSR/プロキシ: 17、課題: P0 0 / P1 6 / P2 12）の一致を確認。
- **QA Engineer A**: **APPROVE（サインオフ）** — FE ビルド/型チェック結果・行番号・回帰マトリクスの正確性、および Senior QA Reviewer の重要度調整（P1→P2-6）と新規 P1 追加に同意。Round 1 履歴の課題番号表記を合意版に統一反映済み。
- **Test Lead**: ソースコードおよび既存 DB（`BE/data/mugestudio.db`）が無変更であることを確認し、最終版として確定。

---

## 8. 推奨アクションプラン（Sprint8 仕上げ）

1. **即時対応（P1 6件の解消 — 優先順）**:
   - **Editor 連携の正常化（P1-1, P1-2, P1-3, P1-4）**: 新規プロジェクト作成時の初期トラック確保、生成クリップの BE `clips` 登録、サウンド追加/アップロード時の `assetId`/`fileId` 送信、トリム/音量スライダーの `pointerup`/デバウンス送信。
   - **T-14 エラー通知修正（P1-5）**: `updateGeneratedClip` の `.catch(() => {})` を撤廃し `ApiClientError` 時のロールバック＋エラー表示を実装。
   - **API キー送信整合（P1-6）**: `custom` / `ace-step` への認証ヘッダ付与または UI 入力制御。
2. **E2E 自動化と回帰防止**:
   - Chrome リモートデバッグ有効環境または Playwright で、上記 P1 修正後の「プロジェクト新規作成 → 音楽生成 → Editor 編集/複製/削除 → Export → リロード復元」の一連ブラウザ E2E を実施。
3. **クリーンアップ（P2）**:
   - `FE/.gitignore` への `*.tsbuildinfo` 追加、`BE/.env.example` と `config.py` の `MUGE_AUDIO_DIR` 統一、`/api-guide`・`FE/readme.md` の最新化。

---

## 9. 修正対応・再テスト記録（2026-12-17）

- **対応ブランチ**: `fix/sprint8-p1-issues`（`connect/fe-be` `b6073b7` より分岐）
- **対応サマリー**: P1 全 6 件および P2 の 11 件（P2-1〜P2-11）を個別コミットで修正済み。残存は次スプリント対象の UI/機能拡張（P2-12：`deleteProject`/`deleteTrack` UI、`GET /exports`、Starlette 警告）のみ。

### コミット履歴

| コミット | 対象課題 | 修正内容 |
| --- | --- | --- |
| `6833864` | **P1-5** (T-14) | 生成メタデータ編集 (`PATCH /api/generations/{id}`) で `ApiClientError` 時にロールバック＋エラー通知を実装 |
| `b863e3c` | **P1-6** | `AceStepProvider`（`ace-step` / `custom`）で DB 保存済み `api_key` を `Authorization: Bearer ...` ヘッダ送信（＋ユニットテスト追加） |
| `d504a28` | **P1-3** | `POST /api/projects` 時に既定トラック `Track 1` を自動作成、FE でも空トラック時に BE トラックを作成してから配置 |
| `d4f8a42` | **P1-2, P2-6** (T-21) | Editor の D&D・Import で `assetId`/`fileId` 送信、Upload audio 時に `uploadStorageFile` 先行実行、`Modal` の空配列安全化 |
| `ca24c11` | **P1-1** (T-21) | 生成完了時に BE `clips` へ自動登録、未登録クリップの編集・複製・削除時の `404 CLIP_NOT_FOUND` を解消 |
| `d553724` | **P1-4** (T-21) | トリムドラッグは `pointerup` 時に 1 回のみ `PATCH` 送信、トラック/クリップ音量スライダーは 250ms デバウンス送信へ改善 |
| `1e06b1c` | **P2-1, P2-5** (T-05) | `BE/.env.example` の `MUGE_AUDIO_DIR` を `./data/audio` に統一、`FE/.gitignore` へ `*.tsbuildinfo` 追加＋Git 追跡解除 |
| `3a10644` | **P2-9, P2-10** | 完了済み生成の `/cancel` 返却に `result` を保持、Storage 削除時に未参照の非デモ `audio_assets` と実ファイルを安全削除 |
| `e01adff` | **P2-2, P2-3** | `AIServiceManager` の `dummy` プロバイダ選択肢保持、`checkConnection` の `ApiClientError` 分岐追加 |
| `44404b2` | **P2-4, P2-7, P2-8** | `tracks/clips`→`generations` 同期の直列化、クライアント専用フォルダ内操作の 404 回避、`Song editor` タイポ修正、未使用デッドコード約 150 行削除 |
| `4984b7f` | **P2-7, P2-11** | `FE/next.config.ts` に `BACKEND_URL` フォールバック追加、`FE/readme.md` を最新接続仕様へ更新 |

### 再テスト結果（修正後）

- **BE 自動テスト (`pytest -v`)**: **25 passed, 0 failed**
- **FE TypeScript 型チェック (`npm run typecheck`)**: **PASS（エラー 0 件）**
- **FE 本番ビルド (`npm run build`)**: **PASS（9/9 ルート生成・警告/エラー 0 件）**

