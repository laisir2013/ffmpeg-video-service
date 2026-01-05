"""
輕量級 FFmpeg 影片合併服務
用於 n8n AI 長影片自動化工廠
"""

import os
import subprocess
import tempfile
import uuid
import requests
from flask import Flask, request, jsonify
from functools import wraps

app = Flask(__name__)

# API Key 認證
API_KEY = os.environ.get('API_KEY', 'default-api-key')

def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get('X-API-Key') or request.headers.get('Authorization', '').replace('Bearer ', '')
        if api_key != API_KEY:
            return jsonify({'error': 'Invalid API key'}), 401
        return f(*args, **kwargs)
    return decorated

def download_file(url, local_path):
    """下載文件到本地"""
    response = requests.get(url, stream=True, timeout=300)
    response.raise_for_status()
    with open(local_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    return local_path

def upload_to_temp_storage(file_path):
    """
    上傳文件到臨時存儲
    這裡使用 file.io 作為臨時存儲（免費，文件會在下載後自動刪除）
    """
    with open(file_path, 'rb') as f:
        response = requests.post(
            'https://file.io',
            files={'file': f},
            timeout=300
        )
    if response.status_code == 200:
        return response.json().get('link')
    return None

@app.route('/health', methods=['GET'])
def health():
    """健康檢查"""
    return jsonify({'status': 'healthy', 'service': 'ffmpeg-video-service'})

@app.route('/api/v1/video/concatenate', methods=['POST'])
@require_api_key
def concatenate_videos():
    """
    合併多個影片
    
    請求格式:
    {
        "video_urls": ["url1", "url2", ...],
        "output_format": "mp4"
    }
    
    或 NCA Toolkit 格式:
    {
        "media_urls": ["url1", "url2", ...],
        "output_format": "mp4"
    }
    """
    try:
        data = request.json
        
        # 支援兩種格式
        video_urls = data.get('video_urls') or data.get('media_urls', [])
        output_format = data.get('output_format', 'mp4')
        
        if not video_urls:
            return jsonify({'error': 'No video URLs provided'}), 400
        
        # 創建臨時目錄
        with tempfile.TemporaryDirectory() as temp_dir:
            # 下載所有影片
            downloaded_files = []
            for i, url in enumerate(video_urls):
                local_path = os.path.join(temp_dir, f'video_{i}.mp4')
                try:
                    download_file(url, local_path)
                    downloaded_files.append(local_path)
                except Exception as e:
                    return jsonify({'error': f'Failed to download video {i}: {str(e)}'}), 400
            
            # 創建 FFmpeg 輸入文件列表
            list_file = os.path.join(temp_dir, 'input_list.txt')
            with open(list_file, 'w') as f:
                for file_path in downloaded_files:
                    f.write(f"file '{file_path}'\n")
            
            # 輸出文件
            output_file = os.path.join(temp_dir, f'output.{output_format}')
            
            # 執行 FFmpeg 合併
            cmd = [
                'ffmpeg',
                '-f', 'concat',
                '-safe', '0',
                '-i', list_file,
                '-c', 'copy',
                '-y',
                output_file
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            
            if result.returncode != 0:
                # 如果 copy 模式失敗，嘗試重新編碼
                cmd = [
                    'ffmpeg',
                    '-f', 'concat',
                    '-safe', '0',
                    '-i', list_file,
                    '-c:v', 'libx264',
                    '-c:a', 'aac',
                    '-y',
                    output_file
                ]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                
                if result.returncode != 0:
                    return jsonify({'error': f'FFmpeg error: {result.stderr}'}), 500
            
            # 上傳輸出文件
            output_url = upload_to_temp_storage(output_file)
            
            if not output_url:
                return jsonify({'error': 'Failed to upload output file'}), 500
            
            return jsonify({
                'success': True,
                'output_url': output_url,
                'video_count': len(video_urls)
            })
            
    except subprocess.TimeoutExpired:
        return jsonify({'error': 'FFmpeg processing timeout'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/v1/video/merge-audio', methods=['POST'])
@require_api_key
def merge_audio():
    """
    將音頻合併到影片
    
    請求格式:
    {
        "video_url": "video_url",
        "audio_url": "audio_url",
        "output_format": "mp4"
    }
    """
    try:
        data = request.json
        
        video_url = data.get('video_url')
        audio_url = data.get('audio_url')
        output_format = data.get('output_format', 'mp4')
        
        if not video_url or not audio_url:
            return jsonify({'error': 'video_url and audio_url are required'}), 400
        
        with tempfile.TemporaryDirectory() as temp_dir:
            # 下載影片和音頻
            video_path = os.path.join(temp_dir, 'video.mp4')
            audio_path = os.path.join(temp_dir, 'audio.mp3')
            
            download_file(video_url, video_path)
            download_file(audio_url, audio_path)
            
            # 輸出文件
            output_file = os.path.join(temp_dir, f'output.{output_format}')
            
            # 執行 FFmpeg 合併音頻
            cmd = [
                'ffmpeg',
                '-i', video_path,
                '-i', audio_path,
                '-c:v', 'copy',
                '-c:a', 'aac',
                '-map', '0:v:0',
                '-map', '1:a:0',
                '-shortest',
                '-y',
                output_file
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            
            if result.returncode != 0:
                return jsonify({'error': f'FFmpeg error: {result.stderr}'}), 500
            
            # 上傳輸出文件
            output_url = upload_to_temp_storage(output_file)
            
            if not output_url:
                return jsonify({'error': 'Failed to upload output file'}), 500
            
            return jsonify({
                'success': True,
                'output_url': output_url
            })
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port)
