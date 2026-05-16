"""
メルカリ出品サポートツール - Webアプリ版
スマホ・PCどちらからでも使えます
"""
from flask import Flask, request, render_template_string, redirect, url_for
import io
import base64
import json
import os
import re
import anthropic
from PIL import Image, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, 'config.json')

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB

def load_config():
    # 環境変数を優先（Railway等のクラウド環境用）
    api_key = os.environ.get('ANTHROPIC_API_KEY', '')
    if api_key:
        return {'api_key': api_key}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_config(data):
    # クラウド環境ではファイル保存をスキップ
    if os.environ.get('ANTHROPIC_API_KEY'):
        return
    try:
        cfg = load_config()
        cfg.update(data)
        with open(CONFIG_FILE, 'w') as f:
            json.dump(cfg, f)
    except Exception:
        pass

def enhance_image(img):
    img = img.convert('RGB')
    if max(img.size) > 1500:
        img.thumbnail((1500, 1500), Image.LANCZOS)
    img = ImageEnhance.Brightness(img).enhance(1.2)
    img = ImageEnhance.Contrast(img).enhance(1.25)
    img = ImageEnhance.Sharpness(img).enhance(1.6)
    img = ImageEnhance.Color(img).enhance(1.15)
    return img

def to_b64(img):
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=92)
    return base64.standard_b64encode(buf.getvalue()).decode()

def analyze(api_key, images_b64):
    client = anthropic.Anthropic(api_key=api_key)
    content = []
    for b64 in images_b64:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}
        })
    content.append({"type": "text", "text": f"""あなたはメルカリの出品・売買に詳しいプロです。
上記{len(images_b64)}枚の商品画像をすべて確認して、実際に売れる出品情報を日本語で作成してください。

【価格設定のルール】
- メルカリでの実際の取引相場を基準にすること
- 「早く売れる価格」を優先（相場より少し安め）
- 新品・未使用でも定価の60〜80%が目安
- 中古・使用品は定価の30〜50%が目安
- 送料込みの場合は送料分（600〜1000円）を引いた額にすること
- price_reasonに価格の根拠を必ず書くこと

【Gemini画像生成プロンプトのルール】
- gemini_promptは英語で書くこと
- 「白背景、プロの商品写真、スタジオ撮影」を必ず含める

JSON形式のみで回答（他のテキスト不要）:
{{
  "title": "出品タイトル（40文字以内）",
  "description": "商品説明（200〜300文字、改行あり）",
  "category": "カテゴリ名",
  "condition": "新品未使用",
  "price_min": 1000,
  "price_max": 2000,
  "price_reason": "価格の根拠",
  "hashtags": ["タグ1","タグ2","タグ3","タグ4","タグ5"],
  "gemini_prompt": "Detailed English prompt for Gemini image generation, pure white background, professional product photography, studio lighting"
}}
conditionは「新品未使用・未使用に近い・目立った傷や汚れなし・やや傷や汚れあり・傷や汚れあり・全体的に状態が悪い」のいずれか。"""})

    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": content}]
    )
    text = msg.content[0].text
    m = re.search(r'\{.*\}', text, re.DOTALL)
    if not m:
        raise ValueError("AIの返答からJSONを取得できませんでした")
    return json.loads(m.group())

# ===== HTML =====

PAGE_TOP = '''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>メルカリ出品サポート</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: #1a1a2e; color: #eee; font-family: "Hiragino Sans","Yu Gothic UI",sans-serif; }
.header { background: #e73c7e; padding: 14px; text-align: center; }
.header h1 { font-size: 18px; font-weight: bold; }
.header p { font-size: 11px; opacity: 0.85; margin-top: 2px; }
.container { max-width: 600px; margin: 0 auto; padding: 16px; }
.card { background: #16213e; border-radius: 12px; padding: 16px; margin-bottom: 14px; }
.card-title { font-size: 13px; font-weight: bold; color: #e73c7e; margin-bottom: 10px; }
.api-row { display: flex; gap: 8px; }
.api-row input { flex: 1; background: #0f3460; border: none; border-radius: 8px; padding: 10px 12px; color: #eee; font-size: 13px; }
.btn-pink { background: #e73c7e; color: white; border: none; border-radius: 8px; padding: 10px 16px; font-size: 13px; cursor: pointer; font-weight: bold; }
.api-status { font-size: 11px; color: #4caf50; margin-top: 6px; }
.file-btn-wrap { text-align: center; padding: 10px 0; }
.file-label { display: inline-block; background: #e73c7e; color: white; border-radius: 10px; padding: 14px 32px; font-size: 16px; font-weight: bold; cursor: pointer; }
input[type=file] { display: none; }
.selected-info { text-align: center; color: #4caf50; font-size: 13px; margin-top: 8px; }
.btn-analyze { width: 100%; background: linear-gradient(135deg,#e73c7e,#c0306a); color: white; border: none; border-radius: 12px; padding: 16px; font-size: 16px; font-weight: bold; cursor: pointer; }
.loading { display: none; text-align: center; padding: 30px; }
.spinner { width: 40px; height: 40px; border: 4px solid #334; border-top-color: #e73c7e; border-radius: 50%; animation: spin 0.8s linear infinite; margin: 0 auto 12px; }
@keyframes spin { to { transform: rotate(360deg); } }
.field { margin-bottom: 14px; }
.field-label { font-size: 12px; font-weight: bold; color: #e73c7e; margin-bottom: 6px; }
.field-value { background: #0f3460; border-radius: 8px; padding: 12px; font-size: 14px; line-height: 1.6; white-space: pre-wrap; word-break: break-all; }
.price-big { font-size: 22px; font-weight: bold; color: #4caf50; }
.price-reason { font-size: 12px; color: #aaa; margin-top: 6px; }
.btn-copy { display: block; width: 100%; background: #0f3460; color: #aaa; border: 1px solid #334; border-radius: 8px; padding: 8px; font-size: 12px; cursor: pointer; margin-top: 6px; text-align: center; }
.btn-blue { display: block; width: 100%; background: #4285f4; color: white; border: none; border-radius: 12px; padding: 14px; font-size: 14px; font-weight: bold; cursor: pointer; text-align: center; text-decoration: none; margin-top: 8px; }
.hint { text-align: center; font-size: 11px; color: #666; margin-top: 6px; }
.error { background: #3d1515; border-radius: 8px; padding: 14px; color: #ff6b6b; font-size: 13px; }
.toast { position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%); background: #333; color: #fff; padding: 10px 24px; border-radius: 20px; font-size: 14px; display: none; z-index: 999; }
</style>
</head>
<body>
<div class="header">
  <h1>📦 メルカリ出品サポート</h1>
  <p>写真をアップロードするだけでAIが出品情報を作成</p>
</div>
<div class="container">
'''

PAGE_BOTTOM = '''
</div>
<div class="toast" id="toast">コピーしました！</div>
<script>
function copyText(id) {
  const el = document.getElementById(id);
  const text = el.innerText;
  navigator.clipboard.writeText(text).then(function() {
    const t = document.getElementById("toast");
    t.style.display = "block";
    setTimeout(function(){ t.style.display = "none"; }, 2000);
  }).catch(function() {
    // フォールバック
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    const t = document.getElementById("toast");
    t.style.display = "block";
    setTimeout(function(){ t.style.display = "none"; }, 2000);
  });
}
function showLoading() {
  document.getElementById("loading").style.display = "block";
  document.getElementById("submit-btn").style.display = "none";
  return true;
}
</script>
</body>
</html>
'''

INDEX_HTML = PAGE_TOP + '''
<!-- APIキー保存フォーム -->
<div class="card">
  <div class="card-title">🔑 Claude APIキー</div>
  <form method="post" action="/save_key">
    <div class="api-row">
      <input type="password" name="api_key" placeholder="sk-ant-api03-..." value="{{ api_key }}">
      <button type="submit" class="btn-pink">保存</button>
    </div>
  </form>
  {% if api_key %}<div class="api-status">✓ 読み込み済</div>{% endif %}
</div>

<!-- 画像アップロード＋解析フォーム -->
<form method="post" action="/analyze" enctype="multipart/form-data" onsubmit="return showLoading()">
  <input type="hidden" name="api_key" value="{{ api_key }}">

  <div class="card">
    <div class="card-title">📷 商品写真（最大5枚）</div>
    <div class="file-btn-wrap">
      <label class="file-label" for="images">📁 写真を選ぶ</label>
      <input type="file" id="images" name="images" accept="image/*" multiple
             onchange="document.getElementById('file-info').textContent = this.files.length + '枚選択中'">
    </div>
    <div class="selected-info" id="file-info"></div>
  </div>

  <div id="loading" class="card loading">
    <div class="spinner"></div>
    <p style="color:#aaa;font-size:13px;">AIが解析中です...<br>15〜30秒かかります</p>
  </div>

  <button type="submit" class="btn-analyze" id="submit-btn">✨ AI分析して出品文を生成</button>
</form>

{% if error %}
<div class="card" style="margin-top:14px">
  <div class="error">❌ {{ error }}</div>
</div>
{% endif %}
''' + PAGE_BOTTOM

RESULT_HTML = PAGE_TOP + '''
<div class="card">
  <div class="field">
    <div class="field-label">📌 タイトル</div>
    <div class="field-value" id="f-title">{{ result.title }}</div>
    <button class="btn-copy" onclick="copyText('f-title')">📋 コピー</button>
  </div>
</div>

<div class="card">
  <div class="field">
    <div class="field-label">📝 説明文</div>
    <div class="field-value" id="f-desc">{{ result.description }}</div>
    <button class="btn-copy" onclick="copyText('f-desc')">📋 コピー</button>
  </div>
</div>

<div class="card">
  <div class="field">
    <div class="field-label">🏷️ カテゴリ・状態</div>
    <div class="field-value" id="f-cat">カテゴリ: {{ result.category }}
状態: {{ result.condition }}</div>
    <button class="btn-copy" onclick="copyText('f-cat')">📋 コピー</button>
  </div>
</div>

<div class="card">
  <div class="field-label">💰 推奨価格</div>
  <div class="price-big" id="f-price">¥{{ "{:,}".format(result.price_min) }} 〜 ¥{{ "{:,}".format(result.price_max) }}</div>
  <div class="price-reason" id="f-reason">📊 {{ result.price_reason }}</div>
  <button class="btn-copy" onclick="copyText('f-price')">📋 コピー</button>
</div>

<div class="card">
  <div class="field">
    <div class="field-label">#️⃣ ハッシュタグ</div>
    <div class="field-value" id="f-tags">{{ result.hashtags | join(' #') | replace(result.hashtags[0], '#' + result.hashtags[0]) }}</div>
    <button class="btn-copy" onclick="copyText('f-tags')">📋 コピー</button>
  </div>
</div>

<div class="card">
  <div class="field">
    <div class="field-label">🎨 Gemini画像生成プロンプト</div>
    <div class="field-value" id="f-gemini">{{ result.gemini_prompt }}</div>
    <button class="btn-copy" onclick="copyText('f-gemini')">📋 コピー</button>
  </div>
  <a class="btn-blue" href="https://gemini.google.com" target="_blank">🌐 Geminiで画像を作る</a>
  <div class="hint">① プロンプトをコピー → ② Geminiを開く → ③ 貼り付けて生成</div>
</div>

<a href="/" style="display:block;text-align:center;color:#aaa;font-size:13px;margin:16px 0;text-decoration:none;">← 別の商品を分析する</a>
''' + PAGE_BOTTOM


@app.route('/', methods=['GET'])
def index():
    cfg = load_config()
    return render_template_string(INDEX_HTML,
                                  api_key=cfg.get('api_key', ''),
                                  error=None)

@app.route('/save_key', methods=['POST'])
def save_key():
    key = request.form.get('api_key', '').strip()
    if key:
        save_config({'api_key': key})
    return redirect('/')

@app.route('/analyze', methods=['POST'])
def analyze_route():
    api_key = request.form.get('api_key', '').strip()
    if not api_key:
        cfg = load_config()
        api_key = cfg.get('api_key', '')
    if not api_key:
        return render_template_string(INDEX_HTML,
                                      api_key='',
                                      error='APIキーを設定してください')

    files = request.files.getlist('images')
    files = [f for f in files if f.filename]
    if not files:
        cfg = load_config()
        return render_template_string(INDEX_HTML,
                                      api_key=cfg.get('api_key', ''),
                                      error='写真を選択してください')

    files = files[:5]
    images_b64 = []
    for f in files:
        img = Image.open(f.stream)
        processed = enhance_image(img)
        images_b64.append(to_b64(processed))

    try:
        result = analyze(api_key, images_b64)
        return render_template_string(RESULT_HTML, result=result)
    except Exception as e:
        import traceback
        with open(os.path.join(BASE_DIR, 'error.log'), 'w', encoding='utf-8') as lf:
            lf.write(traceback.format_exc())
        cfg = load_config()
        return render_template_string(INDEX_HTML,
                                      api_key=cfg.get('api_key', ''),
                                      error=str(e))


if __name__ == '__main__':
    import socket
    import sys
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    port = int(os.environ.get('PORT', 5000))
    hostname = socket.gethostname()
    try:
        local_ip = socket.gethostbyname(hostname)
    except:
        local_ip = '127.0.0.1'
    print('=' * 50)
    print('Mercari Listing Support - Web App')
    print('=' * 50)
    print(f'PC:         http://localhost:{port}')
    print(f'Smartphone: http://{local_ip}:{port}')
    print('=' * 50)
    app.run(host='0.0.0.0', port=port, debug=False)
