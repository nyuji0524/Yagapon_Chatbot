# おしゃべりやがぽん v2

慶應義塾大学 矢上祭実行委員会の専属AI Discord Bot。
Discordの会話を学習し、RAG（検索拡張生成）で質問に回答。ボイスチャンネルでの議事録自動作成やコードレビューなど、委員会活動を幅広くサポートする。

## 主な機能

### 会話学習 & RAG回答
- Discordの会話をバッチ学習（100メッセージ or 2時間ごと）
- Gemini File Search + ローカル完全一致索引によるハイブリッド検索
- 正式文書・本番実装・GitHubソース・Firebase現在値・会話を質問種別ごとに順位付け
- 10月1日切替の矢上祭年度、根拠リンク、「情報なし」判定
- ✅/⚠️/❌の回答評価と認証付き品質ダッシュボード
- メンション or DMで質問可能（DMは登録メンバーのみ）
- 1日400クエリのレート制限

### ボイスチャンネル
- **3つのモード**: listen（聞き専）/ meeting（参加者）/ chat（おしゃべり）
- **音声録音 & 文字起こし**: pycord + Gemini Audio APIで自動文字起こし
- **Discord確定話者ラベル**: ユーザー別受信トラックをサーバー表示名へ確実に紐付け
- **録音優先の長時間処理**: listenは会議中に重いSTTを走らせず、`/leave`後に保存PCM全体を再処理
- **リアルタイム応答**: meeting/chatモードでは会話に参加（15秒間隔）
- **TTS読み上げ**: edge-tts（ja-JP-NanamiNeural）でVCに音声出力
- **議事録自動生成**: `/leave`時にGeminiで構造化議事録を作成 → Google Docsに保存

### 声紋による話者識別
- `/voiceprint register` でVCから10秒間の登録音声を取得し、音質を検証
- `/recording file` でアップロードした対面・混合音声を登録音声と照合
- Discord VCの録音は受信トラックのuser_idを確定情報として使い、声紋推定を行わない
- 十分一致した登録者だけ名前を表示し、未一致話者は `Speaker N` のまま保持
- 声紋照合は確率的なため、公開前に人が話者ラベルを確認

### コードレビュー
- Pull Request作成・更新時に再利用可能なGitHub Actions workflowから実行
- コード差分 + リポジトリ全体のコンテキストを参照
- 重大度別の指摘事項（Critical / Major / Minor / Trivial）
- 指摘はPull Requestのレビューとして投稿（Discordへのpush通知は行わない）

### レポート
- `/report weekly` - 週次レポート生成
- `/report monthly` - 月間報告書生成
- Google Docsへ保存

### スマートリアクション
- Geminiが会話を感情判定（interesting / surprised / funny）
- 10個中2〜3個にリアクションがつく程度の感度
- サーバー独自の絵文字にも対応

### 名言Bot
- `/meigen` - 過去の会話から名言をピックアップ
- 特定ユーザーの名言も検索可能

### 語録辞書
- `/glossary bulk` で一括登録（CSV形式 / →形式）
- `/glossary candidates` で文書抽出候補を確認し、`/glossary approve` で正式登録
- ひらがな読み・別名に対応
- RAG回答・音声文字起こし・議事録の精度向上に活用

### Google Drive連携
- Application Default CredentialsからDrive API・Docs APIへ直接接続
- 議事録名は `yymmdd{会議名}`、文字起こしは保存先直下の `文字起こし` フォルダへ同名で保存
- 議事録は見本に合わせた青緑の見出し、問題・対応などの小見出し、作成者表記、やがぽん画像を含むGoogle Docsとして保存
- 文字起こし・レポートはMarkdown見出しと箇条書きをGoogle Docsの段落スタイルに変換し、Noto Sans JPで保存

### 委員会サーバー・鍵管理
- `/committee_setup` で28th向けロール・カテゴリ・チャンネル・操作パネルを重複なく一括整備
- 実行者にはDiscordのAdministrator権限を持つ `サーバー管理者` ロールを付与
- 表示名は本人がサーバープロフィールで変更し、所属局・学年（`１年生`〜`３年生`）を選んでから登録。通常は慶應メール認証を行い、登録後だけ企画長・役員を個別申請でき、兼任にも対応
- `YAGAPON_COMMITTEE_REGISTRATION_MODE` で登録方式を切り替える。`otp` は確認コードとFirebase保存、`firebase_email_only` は確認コードなしでFirebase保存・やがサポ照合、`local` は従来のDiscord内だけの暫定登録（既定は`otp`）
- 旧設定 `YAGAPON_COMMITTEE_EMAIL_VERIFICATION_ENABLED` は新設定が未指定の場合だけ互換利用する
- 暫定期間にDiscordで承認した企画長・副局長・局長は同期待ちとして保持し、認証を再有効化して本人のメール認証が完了するとFunctionsへ申請・承認を再送してFirebaseへ反映する
- 慶應メールはサーバー資格情報でYaga Supportのusers/staffInfosと照合し、UID確定は非公開申請の管理者承認後に行う。未登録・照合保留でもDiscord登録は継続
- 全28通りの局間連絡は、関係する2局と執行部だけが見えるようDiscord側で手動整備
- 5種類の部室・倉庫鍵を「あけ」「しめ」「さしかえ」ボタンで記録
- 矢上部室（209）は利用者に応じて必要な確認フローを自動表示
- 矢上部室（209・212）のさしかえは、最初に借りた局の委員間だけに制限し、通知にも局を表示
- 鍵の状態・履歴はSQLiteへ永続化し、固定の貸出状況パネル、一定時間後に消える操作通知、長時間所持への確認と報告失敗時の自動再送に対応

## コマンド一覧

| コマンド | 説明 |
|---------|------|
| `/setup` | 初期設定ウィザード（1メッセージ完結型） |
| `/committee_setup` | 28th委員会サーバーのロール・カテゴリ・チャンネル・操作パネルを冪等に整備 |
| `/committee_roles` | 登録後に企画長・役員（副局長・局長）を個別申告 |
| `/guide` | やがぽんと委員会サーバーの使い方をリッチ表示 |
| `/key_status` | 部室・倉庫鍵の現在状況を表示 |
| `/key_force_return <key>` | 鍵の記録を管理者が返却済みに修正 |
| `/reset` | 設定リセット（管理者のみ） |
| `/status` | 現在の設定状況を表示 |
| `/backfill [mode] [days] [channel]` | 差分更新（推奨）または指定期間を安全に再構築 |
| `/ignore` | 現在のチャンネルを学習対象から除外 |
| `/join <mode> [document_url]` | VCに参加。`drive_set`配下のGoogle Docsを会議資料として任意で紐付け |
| `/recording status` | 録音経過時間・受信音声量・トラック数と欠落警告を確認 |
| `/leave` | VC退出。「録音のみ」は保存して終了。「参加者」は議事録も作成 |
| `/recording list [page]` | このサーバーの録音を新しい順に確認（管理者）。全サーバー表示はBot所有者兼管理者のみ |
| `/recording minutes <session_id> [quality] [source]` | 保存した音声から文字起こし・議事録を作成（管理者）。文字起こし再利用と別サーバーの音声はBot所有者兼管理者のみ |
| `/recording file <file> [title]` | Discord添付の音声・動画から作成（100MBまで） |
| `/recording drive <drive_url> <title> [quality]` | `/drive_set`配下の録音・動画から作成（管理者） |
| `/recording job <job_id>` | 同一サーバー・同一チャンネルから処理状況を確認（管理者） |
| `/recording resume <job_id>` | 公開前に中断・失敗した通常ジョブを同じチャンネルで再開（管理者） |
| `/recording review <session_id> [output] [quality]` | 中断録音の文字起こし、または参考議事録も作成。元のチャンネルのみで実行し、DriveやKnowledgeに登録しない（Bot所有者兼管理者） |
| `/member sync` | サーバーメンバーをロールから自動登録 |
| `/member roles` | 役職・担当・学年のロールを分類 |
| `/member register <name> [@user]` | 呼び名を設定 |
| `/member list` | 登録メンバー一覧 |
| `/meigen [@user]` | 名言を表示 |
| `/report weekly` | 週次レポート生成 |
| `/report monthly` | 月間報告書生成 |
| `/voiceprint register [@user]` | 声紋を登録 |
| `/voiceprint list` | 声紋登録済み一覧 |
| `/voiceprint delete [@user]` | 声紋を削除 |
| `/glossary add <term> <def> [reading] [aliases]` | 語録に追加 |
| `/glossary bulk` | 語録を一括登録 |
| `/glossary candidates` | 文書から抽出した確認待ち用語を表示 |
| `/glossary approve <term>` | 候補を確認済み語録として登録 |
| `/glossary list` | 語録一覧 |
| `/glossary delete <term>` | 語録から削除 |
| `/knowledge discord <message_url>` | Discordメッセージと周辺会話をKnowledgeの確認待ち資料として申請（管理者のみ） |
| `/knowledge drive <drive_url>` | Drive資料を要約・構造化してKnowledgeの確認待ち資料として申請（管理者のみ） |
| `/knowledge refresh [mode]` | Discord差分取得と議題別Knowledge整理を即時実行（管理者のみ・固定allowlist必須） |
| `/knowledge status` | 最近の登録申請、機密検知、Draft PR作成状況を確認（管理者のみ） |
| `/knowledge retry <bundle_id>` | 永続outboxに残った申請を再送（管理者のみ） |
| `/corpus delete` | コーパスを完全削除 |

## アーキテクチャ

```
Yagapon_Chatbot/
├── main.py              # エントリポイント（Bot + FastAPI同時起動）
├── Dockerfile           # Python・ffmpeg・音声受信依存を固定
├── compose.yaml         # 常駐・再起動・永続データ・ログ設定
├── requirements.txt
├── .env                 # 環境変数（非公開）
├── bot/
│   ├── client.py        # YagaPon Botクラス（pycord）
│   ├── config.py        # サーバーごとの設定管理
│   ├── corpus.py        # コーパス管理・バッチ学習・RAGクエリ
│   ├── voice.py         # VC録音・文字起こし・リアルタイム応答
│   ├── tts.py           # edge-tts音声生成
│   ├── reactions.py     # スマートリアクション
│   ├── key_management.py# 鍵の状態・承認・通知・Discord UI
│   ├── reports.py       # 週次・月次レポート生成
│   ├── gdrive.py        # Drive API・Docs API連携
│   └── commands/
│       ├── setup.py     # /setup ウィザード
│       ├── reset.py     # /reset
│       ├── status.py    # /status
│       ├── backfill.py  # /backfill
│       ├── ignore.py    # /ignore
│       ├── voice_cmd.py # /join, /leave
│       ├── member.py    # /member サブコマンド群
│       ├── meigen.py    # /meigen
│       ├── report.py    # /report サブコマンド群
│       ├── voiceprint.py# /voiceprint サブコマンド群
│       ├── glossary.py  # /glossary サブコマンド群
│       └── corpus_cmd.py# /corpus サブコマンド群
└── api/
    ├── server.py        # FastAPIアプリ
    └── routes.py        # /health, /status, /ask, /backfill
```

## 技術スタック

- **Discord**: py-cord 2.7+ (DAVE voice receive patch適用)
- **AI**: Google Gemini（用途別モデルへの移行中）
- **TTS**: edge-tts（ja-JP-NanamiNeural）
- **API**: FastAPI + uvicorn（同一asyncioループ）
- **Drive**: Google Drive API + Google Docs API（ADC）
- **インフラ**: Docker Compose + GCE

## セットアップ

### 1. 環境変数

`.env` ファイルを作成：

```
GOOGLE_API_KEY=your_gemini_api_key
YAGAPON_AI_PROFILE=budget
# budgetは3.1 Flash-Lite中心。予算確保後はqualityへ変えると3.8中心へ戻る。
# YAGAPON_RAG_MODEL等を指定すると用途単位でprofileを上書きできる。
YAGAPON_DAILY_QUERY_LIMIT=50
YAGAPON_RAG_NORMAL_OUTPUT_TOKENS=2048
YAGAPON_RAG_COMPREHENSIVE_OUTPUT_TOKENS=6144
YAGAPON_RAG_SEARCH_TOP_K=8
YAGAPON_RAG_COMPREHENSIVE_SEARCH_TOP_K=12
YAGAPON_BACKFILL_CONCURRENCY=3
YAGAPON_FILE_SEARCH_UPLOAD_START_TIMEOUT_SECONDS=180
YAGAPON_FILE_SEARCH_AMBIGUOUS_START_GRACE_SECONDS=3600
YAGAPON_FILE_SEARCH_INDEX_TIMEOUT_SECONDS=1800
YAGAPON_RAG_DB_PATH=/data/rag.sqlite3
YAGAPON_KEY_DB_PATH=/data/key-management.sqlite3
YAGAPON_KEY_REMINDER_HOURS=8
YAGAPON_KEY_REMINDER_REPEAT_HOURS=12
YAGAPON_KEY_NOTIFICATION_TTL_SECONDS=300
YAGAPON_RAG_TRACE_CONTENT=false
YAGAPON_RAG_REQUIRE_ANSWER_STATUS=false
YAGAPON_RAG_REQUIRE_GROUNDING_SUPPORTS=false
YAGAPON_RAG_FESTIVAL_FILTER_ENABLED=false
YAGAPON_MINUTES_IMAGE_URL=https://raw.githubusercontent.com/nyuji0524/Yagapon_Chatbot/main/assets/yagapon_minutes.png
DISCORD_TOKEN=your_discord_bot_token
YAGAPON_API_TOKEN=generate_a_long_random_token
API_HOST=http://your-server-ip:8000
API_PORT=8000
GOOGLE_OAUTH_AUTHORIZED_USER_JSON=
GOOGLE_SERVICE_ACCOUNT_JSON=
YAGAPON_CONFIG_PATH=/data/server_config.json
YAGAPON_CATALOG_PATH=/data/knowledge-catalog.json
YAGAPON_CATALOG_MODEL=gemini-3.1-flash-lite
YAGAPON_CATALOG_PASSES=2
YAGAPON_VOICEPRINT_DIR=/data/voiceprints
YAGAPON_RECORDING_DIR=/data/recordings
YAGAPON_TRANSCRIPT_DIR=/data/transcripts
YAGAPON_REPLAY_DIR=/data/replays
YAGAPON_KNOWLEDGE_OUTBOX=/data/knowledge-outbox
YAGAPON_KNOWLEDGE_REPOSITORY=YagamiFes-IT/YagamiFes-IT-Knowledge
YAGAPON_KNOWLEDGE_BASE_BRANCH=main
YAGAPON_KNOWLEDGE_GCS_BUCKET=yagamiatlas-yagapon-knowledge-intake
YAGAPON_KNOWLEDGE_INTAKE_DISPATCH_ENABLED=true
YAGAPON_KNOWLEDGE_INTAKE_WORKFLOW=yagapon-intake.yml
# 本番のApp ID / installation ID / 専用PEM mountはdeploy.envで設定する
YAGAPON_KNOWLEDGE_INCLUDE_MINUTES=true
YAGAPON_KNOWLEDGE_CURATION_ENABLED=false
YAGAPON_KNOWLEDGE_CURATION_BATCH=3
# 正のDiscord channel IDのみ。1件でも不正値があれば整理をfail closedで保留する。
YAGAPON_KNOWLEDGE_CURATION_CHANNEL_IDS=
YAGAPON_KNOWLEDGE_CURATION_STATE=/data/knowledge-curation.sqlite3
YAGAPON_KNOWLEDGE_PIPELINE_LOCK=/data/knowledge-pipeline.lock
YAGAPON_KNOWLEDGE_CURATION_MODEL_CALLS_PER_RUN=2
YAGAPON_KNOWLEDGE_CURATION_MODEL=
YAGAPON_KNOWLEDGE_CURATION_USE_BATCH_API=true
YAGAPON_KNOWLEDGE_CURATION_GENERATIONS_PER_RUN=1
YAGAPON_KNOWLEDGE_CURATION_MAX_OPEN_BUNDLES=5
YAGAPON_KNOWLEDGE_CURATION_INTERVAL_SECONDS=21600
YAGAPON_KNOWLEDGE_CURATION_RETRY_SECONDS=900
# scheduler有効時・全期間候補化時は、下のproducer stateと同じ解決先が必須
YAGAPON_KNOWLEDGE_BACKFILL_STATE=/data/scheduled-backfill-state.json
YAGAPON_KNOWLEDGE_BACKFILL_MAX_AGE_SECONDS=28800
# true時はGuild allowlistが必須。Channelは任意の絞り込み
YAGAPON_SCHEDULED_BACKFILL_ENABLED=false
YAGAPON_SCHEDULED_BACKFILL_GUILD_IDS=your_discord_guild_id
# 空なら/ignore・denyを除く全TextChannel/public threadを動的取得
YAGAPON_SCHEDULED_BACKFILL_CHANNEL_IDS=
YAGAPON_SCHEDULED_BACKFILL_STATE=/data/scheduled-backfill-state.json
# curationの6時間周期より古いcheckpointを使わないよう、同じ6時間周期を推奨
YAGAPON_SCHEDULED_BACKFILL_INTERVAL_SECONDS=21600
YAGAPON_SCHEDULED_BACKFILL_RETRY_SECONDS=900
YAGAPON_SCHEDULED_BACKFILL_INITIAL_DELAY_SECONDS=300
YAGAPON_MAX_RECORDING_BYTES=0
YAGAPON_RECORDING_FREE_SPACE_RESERVE_BYTES=2147483648
YAGAPON_MIN_RECORDING_HEADROOM_BYTES=67108864
YAGAPON_CAPTURE_HEALTH_MAX_SILENCE_SECONDS=300
YAGAPON_CAPTURE_ALERT_COOLDOWN_SECONDS=300
YAGAPON_CAPTURE_DURABILITY_INTERVAL_SECONDS=10
YAGAPON_STOP_RECORDING_TIMEOUT_SECONDS=10
YAGAPON_CAPTURE_DAVE_READY_TIMEOUT_SECONDS=15
YAGAPON_MAX_IMPORTED_SOURCE_BYTES=1073741824
YAGAPON_MAX_IMPORTED_DURATION_SECONDS=14400
YAGAPON_KNOWLEDGE_GUILD_ID=your_discord_guild_id
YAGAPON_KNOWLEDGE_ALLOWED_GUILD_IDS=your_discord_guild_id
YAGAPON_MEETING_EXPORT_CHANNEL_IDS=
YAGAPON_KNOWLEDGE_DENY_CHANNEL_IDS=
YAGAPON_KNOWLEDGE_DENY_CHANNEL_TERMS=選考
YAGAPON_SOURCE_INDEX_ENABLED=false
YAGAPON_SOURCE_INDEX_STATE=/data/source-index-state.json
YAGAPON_SOURCE_GITHUB_APP_ID=
YAGAPON_SOURCE_GITHUB_APP_INSTALLATION_ID=
YAGAPON_SOURCE_GITHUB_APP_PRIVATE_KEY_HOST_FILE=/etc/yagapon/secrets/github-app-private-key.pem
YAGAPON_SOURCE_GITHUB_APP_PRIVATE_KEY_FILE=/run/secrets/github-app-private-key.pem
YAGAPON_SOURCE_GITHUB_TOKEN=
YAGAPON_SOURCE_GITHUB_TOKEN_FILE=
YAGAPON_SOURCE_REQUIRE_FULL_MANIFEST=true
# 空欄でsource_index/repositories.yamlのレビュー済みentryをすべて選ぶ
YAGAPON_SOURCE_REPOSITORIES=
YAGAPON_SOURCE_HISTORY_SINCE=2024-10-01T00:00:00+09:00
YAGAPON_SOURCE_HISTORY_COMMITS_PER_CYCLE=100
YAGAPON_FIREBASE_KNOWLEDGE_ENABLED=false
YAGAPON_FIREBASE_KNOWLEDGE_BACKEND=public
YAGAPON_FIREBASE_KNOWLEDGE_PROJECT=yagamy26th
YAGAPON_FIREBASE_KNOWLEDGE_API_KEY=
YAGAPON_FIREBASE_KNOWLEDGE_EMULATOR_HOST=support-firestore:8080
YAGAPON_FIREBASE_KNOWLEDGE_TIMEOUT_SECONDS=8
YAGAPON_FIREBASE_KNOWLEDGE_CACHE_SECONDS=60
YAGAPON_FIREBASE_KNOWLEDGE_LIMIT=100
YAGAPON_FIREBASE_KNOWLEDGE_MAX_DOCUMENTS=2000
```

`YAGAPON_SCHEDULED_BACKFILL_ENABLED=true`または管理者の全期間候補化を使う場合、
`YAGAPON_KNOWLEDGE_BACKFILL_STATE`と`YAGAPON_SCHEDULED_BACKFILL_STATE`は解決後に同じファイルを
指す必要がある。未設定・不一致なら古いACL checkpointを信頼せず、全期間取得と整理をfail closedで止める。

Firebase現在値の`public` backendは未認証RESTを使うため、Firestore Security Rulesが適用される。
`firestore`を指定した場合はADCがRulesを迂回するため、専用サービスアカウントと最小権限を使う。
資格情報がプロジェクトを広く読み取れる場合でも、回答へ渡すのはcollection/pathとfieldをレビュー済みの
安全投影だけである。Knowledge Readerは書込みAPIを持たない専用clientを使い、取得時のfield maskでも
未許可fieldを落とす。map型も子キーと型を固定し、署名・認証情報、個人連絡先を含む値をモデル入力前に
除外する。Firestore document ID/pathは回答やモデル入力へ渡さない。決定論的一覧表示でも同じfield契約を
再検証するため、個人情報・個票・申請・会計・認証情報を動的な質問で読み出すことはない。
非公開リポジトリをソース索引へ含める場合、本番では組織の`All repositories`へインストールした
read-only GitHub Appを使う。権限は`Contents: Read-only`と自動付与される`Metadata: Read-only`だけにする。
App自体は組織の全repositoryを読めるが、source indexは`source_index/repositories.yaml`のレビュー済み
entryだけをinstallation tokenへ指定して取り込む。本番は`YAGAPON_SOURCE_REQUIRE_FULL_MANIFEST=true`かつ
`YAGAPON_SOURCE_REPOSITORIES`を空欄にし、manifest追加時に古い固定リストで対象が欠落することを防ぐ。
ローカルで意図的に対象を絞る場合だけfull-manifest guardを無効にして明示allowlistを指定する。
未知のrepositoryを列挙・自動索引しない。環境変数が空でも対象はmanifest内の全entryであり、組織の
全repositoryではない。private keyはSecret Managerから共有data path外へ0600で展開し、source workerだけへread-only mountする。
`YAGAPON_SOURCE_GITHUB_TOKEN`は
ローカル移行時の互換経路に限り、個人の広権限な`gh` OAuth tokenは本番へ置かない。

会議の共有Drive・Knowledgeへの自動外部化は、`@everyone`が元チャンネルを同等に
閲覧できる場合、または閲覧者の一致を運用確認したチャンネル/カテゴリIDを
`YAGAPON_MEETING_EXPORT_CHANNEL_IDS`へ明示した場合だけ行う。未指定の限定チャンネルは、
ローカル文字起こしとDiscord ACL付きFile Searchに保存する。

`YAGAPON_MINUTES_IMAGE_URL` はGoogle Docs APIから認証なしで取得できる公開URLが必要です。
既定値は公開リポジトリ上の画像です。リポジトリを非公開化する場合は、Cloud Storageなどの
公開配信URLへ必ず変更してください。

RAGと回答生成はGemini 3.8 Flash、音声認識はGemini 3.5 Transcribe、
短い要約やリアクション判定はFlash-Liteを既定値にする。モデル名は環境変数で
切り戻せる。TTSは引き続きedge-ttsを使う。料金前提と予算ガードは
[`docs/ai-model-budget.md`](docs/ai-model-budget.md)を参照。

`YAGAPON_API_TOKEN` は `/status`、`/ask`、`/backfill` APIのBearer認証に使う。
Driveへ人間のGoogleアカウントとして保存する場合は、OAuthのauthorized-user JSONを
`GOOGLE_OAUTH_AUTHORIZED_USER_JSON`へ直接設定するか、コンテナ内のread-onlyファイルパスを
指定する。この値はサービスアカウントとADCより優先される。GCEではSecret Managerから
`/data/google-drive-oauth.json`へ配置し、Compose変数`YAGAPON_GOOGLE_OAUTH_FILE`で参照する。
`GOOGLE_SERVICE_ACCOUNT_JSON`は移行中の互換用途だけに残し、新規のJSON鍵は発行しない。

### 2. Dockerで起動

```bash
mkdir -p data
docker compose up --build
```

コンテナにはffmpeg、libopus、音声受信用Pycordの固定コミットが含まれる。設定と音声サンプルは`data/`に永続化される。VC録音は`data/recordings/`へPCMと受信順timelineを非バッファ書込みし、既定10秒ごとに全トラックを`fsync`するため、メモリ量を録音時間に依存させずプロセス異常終了時の末尾損失も抑える。逐語文字起こしは議事録とは別に`data/transcripts/`とGoogle Docsへ保存し、同じ場所の`*.provenance.json`に最終文字起こしの完全性と録音経路の健全性を保存する。正常配信・復旧・再処理の成否を問わず、PCM、timeline、セッションmetadataは自動削除せず、明示削除まで再処理可能な状態で保持する。起動時のretention cleanupも録音ディレクトリを変更しない。ディスク空き容量の監視と、確認後の明示的な削除は運用者の責任で行う。

`/recording drive`は、同じサーバーで`/drive_set`したフォルダ配下のGoogle Driveファイルだけを受け付ける。録音・動画を一時ダウンロードし、ffmpegで48kHz stereo PCMへストリーム変換しながら通常の耐久録音形式へ保存するため、元ファイルとPCMを同時にメモリへ載せない。既定では1GiB・4時間を上限とし、変換後は通常の再処理経路で文字起こし、要約、議事録、Drive出力を作る。任意の外部URLはSSRFと権限漏えいを避けるため受け付けない。

Discordの音声E2EE（DAVE）は受信準備完了後に録音を開始し、準備前の暗号化packetや復号に失敗したpacketをOpusへ渡さない。一時切断時は既存セッションを終了せず、DAVEを含む受信状態を再確立して同じ耐久録音へ追記する。復旧処理中は「人がいない」判定による自動退出を抑止する。

録音中に既定5分間PCMが増えない場合は、実際に全員が無言のケースも含む運用警告を元VCの内蔵テキストchatへ一度だけ通常通知する。PCMの増加を確認すると静かな復旧通知を一度だけ送る。警告後も録音は継続するが、終了まで新しいPCMを一度も確認できなければ完全性を証明できないため自動議事録公開を止め、保存済みPCMからの手動再処理対象にする。Discord切断・recorder停止、容量上限、PCM/timeline/metadataの書込異常、fsync/cleanup異常は即座に完全性障害として警告し、不完全な自動公開を止める。通知はincident状態とcooldownで抑制し、メンションを許可しない。

プロセスが録音中に強制終了した場合、次回起動時に未完了セッションを`capture_interrupted`へ隔離し、元PCM/timelineを変更せず元VCへ再処理案内を通知する。通常の自動復旧キューには流さないため、途中までの音声が完全な会議として公開されることはない。

通常は `/join` で「録音のみ」を選び、`/leave` の後に表示されたセッションIDを `/recording minutes` に渡す。IDを忘れた場合は `/recording list` を使う。作成先は実行したチャンネルと設定済みのDrive。旧 replay の通常処理は minutes の source へ、中断録音と旧 partial_minutes は review の output へ統合した。文字起こし再利用にも元音声と完全性の証明が必要。進捗確認・再開には開始時のジョブID（replay-…）を使う。旧ジョブID、API、Driveの重複防止キーは変更しない。

`/leave`の最終文字起こしは既定10分を対話上限とする。上限に達しても録音を失敗扱いで削除せず、PCMと途中経過を保持して常駐の復旧ループへ引き継ぐ。プロセス停止時も全体60秒、音声保存40秒の単一deadline内で先に録音末尾をfsyncし、Dockerの90秒graceを超えて強制終了されないようにする。

VC終了時には生文字起こしとAI要約を`data/knowledge-outbox/`へ必ず保存する。本番では
`YAGAPON_KNOWLEDGE_GCS_BUCKET`へcreate-onlyで候補を送り、Knowledgeリポジトリ自身の
GitHub Actionsが専用ブランチとDraft PRを作る。BotにはContents/Pull requests権限を渡さず、
整理直後の`workflow_dispatch`だけをKnowledge専用`actions:write` GitHub Appの短命tokenで要求する。
204応答は要求受付であり、PR URLを確認するまではPR作成済み・更新完了とは表示しない。
source reader用`contents:read` Appとは鍵・installation・mountを共有しない。
詳細なAI議事録は`YAGAPON_KNOWLEDGE_INCLUDE_MINUTES=true`の場合だけ含める。
キュー送信に失敗してもoutboxを削除しない。

Discord会話とDrive資料の正式ナレッジ化は、無条件の自動昇格ではなく
[`/knowledge`登録フロー](docs/knowledge-registration-flow.md)を使う。登録内容は必ず`status: draft`で
outboxへ残り、機密検知を通過した場合だけDraft PRになる。PR上で原本、公開範囲、年度、分類、
既存正本との重複を人が確認し、マージ後に承認済み状態へ変更された文書だけをRAGの強い根拠にする。

バックグラウンド起動：

```bash
docker compose up -d
docker compose logs -f yagapon
```

GCEではsystemdからComposeを管理し、再起動後も自動復旧させる。詳しくは[デプロイ手順](deploy/README.md)を参照。

### 3. Discord設定

1. Discordサーバーで `/setup` を実行し、RAG・メンバー同期・履歴取込みを設定
2. 28th委員会サーバーで `/committee_setup` を実行し、ロール・カテゴリ・チャンネル・鍵管理を一括整備

`/committee_setup` は必要なロール・カテゴリ・チャンネルを再利用し、不足分だけ作成する。
旧学年ロール `1年`・`2年`・`3年` がある場合は、所属者を `１年生`・`２年生`・`３年生` へ移してから旧ロールを削除する。
再実行しても重複作成せず、通常チャットや28通りの局間連絡チャットへ案内メッセージは投稿しない。
ロール選択・鍵操作・鍵状況の操作パネルだけを設置する。局間専用チャンネルは
関係する2局と執行部だけに表示する。矢上部室（209）で確認が必要な操作は非公開の `#209利用申請` へ
届き、渉外局または執行部が承認・却下する。`#報告` の一時通知は既定で5分後に削除され、
`#鍵管理状況` は固定された現在状況だけを更新する。

Yaga Support照合は `YAGAPON_SUPPORT_BACKEND` で明示的に切り替える。既定の `disabled` では
Firestoreへ接続しない。開発時は次の手順でFirestore Emulatorとテストデータを起動できる。

```bash
docker compose --profile support-emulator up -d support-firestore
docker compose --profile support-emulator run --rm support-emulator-seed
YAGAPON_SUPPORT_BACKEND=emulator \
YAGAPON_SUPPORT_FIREBASE_PROJECT=demo-yagapon-support \
YAGAPON_SUPPORT_FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 \
YAGAPON_SUPPORT_ROLE_SYNC_ENABLED=true \
  .venv/bin/pytest -q tests/test_support_directory_emulator.py
docker compose --profile support-emulator down
```

Emulator UIは `http://127.0.0.1:4000` で確認できる。本番移行時だけバックエンドを `firestore`、
プロジェクトを本番IDへ変更し、GCEサービスアカウントへ必要最小限のFirestore IAMを付与する。
`YAGAPON_SUPPORT_ROLE_SYNC_ENABLED=true` の場合だけ、局・学年の再照合と管理者承認が完了した
既存利用者へ `矢上祭実行委員` ロールをサーバー側から追記する。クライアントの自己申告だけを
根拠にYaga Support権限を変更しない。

## 開発・テスト

Python 3.12を使用する。

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

Pull Requestと`main`へのpushでは、GitHub Actionsがlint、単体テスト、Dockerイメージのビルドを確認する。
`main`のCI成功後はArtifact Registryへイメージをpushし、Compute Engine上のDocker Composeを
自動更新する。初期IAM・Variables設定は[デプロイ手順](deploy/README.md)を参照。

Google共有ドライブからKnowledge用draftを作る手順は[Drive同期設計](docs/google-drive-knowledge-sync.md)を参照。
Discord・Drive資料を選択してKnowledgeへ申請する手順は[Knowledge登録フロー](docs/knowledge-registration-flow.md)を参照。
File Searchの文書設計、backfill手順、監査結果は[ナレッジ品質とbackfill運用](docs/file-search-operations.md)を参照。
年度別検索、品質ダッシュボード、評価セット、Knowledge差分索引の運用は
[RAG品質・年度・評価](docs/rag-quality-operations.md)を参照。
既存文書から用語・人名候補を一括生成し、管理画面から確認・編集するための仕様は
[用語・人名カタログ](docs/knowledge-catalog.md)を参照。

承認済みGitHubリポジトリ（Bot、Yaga Support、Functions、Web、Yagamy、Knowledge）のソース同期は
`python -m source_index --dry-run`で対象を確認してから
`YAGAPON_SOURCE_INDEX_ENABLED=true`にする。privateリポジトリはread-only GitHub Appの
App ID、installation ID、private-keyファイルで読み取る。installation tokenは短命で自動更新され、
Knowledgeへの書き込みには使わない。PEMは共有`/data`へ置かず、`source-index-watch`だけの
`/run/secrets` read-only bindから読む。`*_FILE`を使えばSecret Managerから0600でmountした値を
環境変数へ展開せずに利用できる。Knowledgeリポジトリはfront matterが`active`または
`historical`の文書だけを`curated`として同期し、`draft`と
`needs-review`は検索対象へ昇格させない。tokenはmanifest（ローカルsubset時のみmanifestとenvの積集合）で
明示選択したリポジトリだけに限定し、
本文やログへ出力しない。

現在のmainはcommit固定URL付きの`source_code`として、過去の変更はcommit日時・SHA・変更path・diffを
持つ`source_code_history`として索引する。履歴は一度に全件取得せず、新着を優先しながら永続cursorで
2024-10-01以降へ遡る。履歴は実装経緯の根拠であり、`deployed_implementation`とは扱わない。

Firebaseの現在値照会はFile Searchへ保存せず、質問時にallowlist済みの公開運用コレクションだけを
読み取る。`support/functions/users`、申請、整理券取得者、利用ログ、会計情報は対象外である。

## マルチギルド対応

複数の局（サーバー）で同時利用可能。各サーバーごとに独立したコーパス・設定・メンバー管理。

## ライセンス

Private - 矢上祭実行委員会 IT局
