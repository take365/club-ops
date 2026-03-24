# CLUB 管理システムデモ

黒服向け業務を中心にした、クラブ/キャバクラ運用デモです。  
現在は `フロア管理` を中心に、`出勤管理`、`日次管理`、`会計確認`、`AI操作` を触れます。

## 公開中の範囲

- フロア管理
  - 新規受付
  - 注文追加
  - キャスト追加
  - 延長
  - 詳細確認
  - 会計確定
- 出勤管理
  - 出勤
  - 休憩
  - 退勤
- 日次管理
  - レジ準備
  - 途中回収
  - 日払い
  - 前借り
  - 天引き
  - 経費
  - レジ締め
  - 売上内容確認
- AI操作
  - フロア管理のみ対応
  - 音声入力は `Web Speech API`
  - 解釈は OpenAI API

## 整備中

- オーナー権限画面
- キャスト権限画面
- 給与締め
- 管理画面の公開導線

画面上では `この画面は現在整備中です。` と表示する構成にしています。開発再開の予定は今のところありません。

## デモアカウント

- 黒服権限
  - `floor / floorpass`
- オーナー権限
  - 現在整備中
- キャスト権限
  - 現在整備中

## デモ状態

- デモ日付: `2020-01-13`
- デモ時刻: `2020-01-13 23:30`
- 業務データは `2020-01-13` に紐づくものだけ残しています

## デモ利用時の注意

- 自由に操作して問題ありません
- ただし、デモ環境のデータは永続的には保持されません
- 一定時間後または再起動時に初期状態へ戻る前提です
- AI操作は OpenAI API を使うため、想定コスト超過などで一時的に利用できなくなる場合があります
- AI操作が使えない場合は通常の画面操作を利用してください

## ローカル起動

前提:

- Python 3.12 系
- 仮想環境 `.venv`

起動:

```bash
.venv/bin/python src/manage.py runserver 127.0.0.1:8000
```

URL:

```text
http://127.0.0.1:8000/
```

## デモ用 Docker

単一コンテナで起動します。`SQLite` を同梱し、起動時に毎回初期DBをコピーします。  
停止後に状態を残さないデモ用途を想定しています。

起動:

```bash
docker compose -f docker-compose.demo.yml up --build
```

停止:

```bash
docker compose -f docker-compose.demo.yml down
```

補足:

- `src/db.sqlite3` をイメージに含めています
- 起動時に `db.seed.sqlite3 -> db.sqlite3` をコピーします
- 永続ボリュームは使っていません
- `.env` は compose の `env_file` で読み込みます

## 主要ルート

- ログイン
  - `/accounts/login/`
- システム紹介
  - `/intro/`
- フロア管理
  - `/sales/floor/`
- 出勤管理
  - `/attendance/status/`
- 日次管理
  - `/cashbook/`

## 画面キャプチャ

紹介ページで使用している画像:

- `src/static/intro/floor_management.png`
- `src/static/intro/attendance_management.png`
- `src/static/intro/cashbook_daily.png`
- `src/static/intro/slip_detail_checkout.png`

### フロア管理

![フロア管理](src/static/intro/floor_management.png)

### 出勤管理

![出勤管理](src/static/intro/attendance_management.png)

### 日次管理

![日次管理](src/static/intro/cashbook_daily.png)

### 会計確認

![会計確認](src/static/intro/slip_detail_checkout.png)

## 開発メモ

- コードが一次情報という前提で、長い設計書は削除しています
- 仕様確認は `templates/`, `views.py`, `services.py`, `models.py` を直接見る運用です
