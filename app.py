from flask import Flask, render_template, request, jsonify, send_file
import os
import numpy as np
import soundfile as sf
from scipy import signal
import librosa
import io
import tempfile
import uuid
from werkzeug.utils import secure_filename
from datetime import datetime
import json

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max file size
app.config['UPLOAD_FOLDER'] = 'temp_uploads'
app.config['PROCESSED_FOLDER'] = 'temp_processed'

# Create directories if they don't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['PROCESSED_FOLDER'], exist_ok=True)

# Allowed file extensions
ALLOWED_EXTENSIONS = {'wav', 'mp3', 'flac', 'm4a', 'ogg', 'webm'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

class GuitarProcessor:
    """
    Advanced acoustic-to-electric guitar processor using DSP techniques
    """
    
    @staticmethod
    def highpass_filter(x, sr, cutoff=80):
        """Remove low-frequency rumble"""
        nyquist = sr / 2
        normalized_cutoff = cutoff / nyquist
        b, a = signal.butter(2, normalized_cutoff, btype='high')
        return signal.filtfilt(b, a, x)
    
    @staticmethod
    def transient_shaper(x, attack_gain=2.0, release_time=0.1, sr=44100):
        """Enhance pick attack for electric guitar feel"""
        # Simple envelope follower
        envelope = np.abs(x)
        
        # Smooth the envelope
        alpha = np.exp(-1.0 / (release_time * sr))
        smoothed_env = np.zeros_like(envelope)
        
        for i in range(1, len(envelope)):
            smoothed_env[i] = max(envelope[i], alpha * smoothed_env[i-1])
        
        # Create transient emphasis
        transient_emphasis = 1.0 + (attack_gain - 1.0) * (envelope - smoothed_env)
        transient_emphasis = np.clip(transient_emphasis, 0.1, attack_gain)
        
        return x * transient_emphasis
    
    @staticmethod
    def parametric_eq(x, sr, low_gain=1.0, mid_gain=1.5, high_gain=2.0):
        """Apply parametric EQ for electric guitar tone shaping"""
        # Low shelf (around 200Hz)
        low_freq = 200
        sos_low = signal.butter(2, low_freq / (sr/2), btype='low', output='sos')
        low_filtered = signal.sosfilt(sos_low, x)
        
        # High shelf (around 3kHz for presence)
        high_freq = 3000
        sos_high = signal.butter(2, high_freq / (sr/2), btype='high', output='sos')
        high_filtered = signal.sosfilt(sos_high, x)
        
        # Mid calculation
        mid_filtered = x - low_filtered - high_filtered
        
        # Apply gains
        result = (low_filtered * low_gain + 
                 mid_filtered * mid_gain + 
                 high_filtered * high_gain)
        
        return result
    
    @staticmethod
    def waveshape_distortion(x, gain=3.5, mix=0.8):
        """Apply tube-style distortion with adjustable gain"""
        # Pre-gain
        driven = x * gain
        
        # Tube-style soft clipping
        # Uses asymmetric clipping for more natural sound
        positive_clip = np.where(driven >= 0, 
                                np.tanh(driven * 0.7), 
                                driven * 0.9)
        
        # Apply asymmetric clipping
        distorted = np.where(positive_clip >= 0,
                           positive_clip,
                           np.tanh(positive_clip * 1.2) * 0.8)
        
        # Mix with dry signal
        result = mix * distorted + (1 - mix) * x
        
        # Normalize
        max_val = np.max(np.abs(result))
        if max_val > 0:
            result = result / max_val * 0.95
            
        return result
    
    @staticmethod
    def amp_simulation(x, sr):
        """Simple amp simulation using filtering"""
        # Amp-like frequency response
        # Slight mid scoop with presence boost
        
        # Mid scoop around 500Hz
        sos_notch = signal.butter(2, [400, 800], btype='bandstop', fs=sr, output='sos')
        scooped = signal.sosfilt(sos_notch, x)
        
        # Presence boost around 5kHz
        sos_presence = signal.butter(2, [4000, 6000], btype='bandpass', fs=sr, output='sos')
        presence = signal.sosfilt(sos_presence, x)
        
        # Combine
        result = scooped + presence * 0.3
        
        return result
    
    @staticmethod
    def cabinet_simulation(x, sr):
        """Simulate speaker cabinet response"""
        # Create a simple impulse response for cabinet simulation
        # This is a simplified version - in production you'd use actual IRs
        
        # Low-pass filter to simulate speaker rolloff
        cutoff = 6000  # Speaker cabinet typically rolls off around 6kHz
        sos = signal.butter(4, cutoff / (sr/2), btype='low', output='sos')
        filtered = signal.sosfilt(sos, x)
        
        # Add slight resonance around 100Hz (cabinet resonance)
        sos_resonance = signal.butter(2, [80, 120], btype='bandpass', fs=sr, output='sos')
        resonance = signal.sosfilt(sos_resonance, x)
        
        result = filtered + resonance * 0.2
        
        return result
    
    @staticmethod
    def dynamic_compressor(x, sr, threshold=0.6, ratio=4.0, attack_ms=5, release_ms=50):
        """Apply dynamic compression for sustain"""
        attack_samples = int(attack_ms * sr / 1000)
        release_samples = int(release_ms * sr / 1000)
        
        # Envelope follower
        envelope = np.abs(x)
        gain_reduction = np.ones_like(x)
        
        for i in range(1, len(x)):
            if envelope[i] > threshold:
                # Calculate gain reduction
                overage = envelope[i] - threshold
                target_gain = 1.0 - (overage * (ratio - 1) / ratio)
                
                # Apply attack/release
                if gain_reduction[i-1] > target_gain:
                    # Attack
                    alpha = np.exp(-1.0 / attack_samples) if attack_samples > 0 else 0
                    gain_reduction[i] = alpha * gain_reduction[i-1] + (1 - alpha) * target_gain
                else:
                    # Release
                    alpha = np.exp(-1.0 / release_samples) if release_samples > 0 else 0
                    gain_reduction[i] = alpha * gain_reduction[i-1] + (1 - alpha) * target_gain
            else:
                # Release towards 1.0
                alpha = np.exp(-1.0 / release_samples) if release_samples > 0 else 0
                gain_reduction[i] = alpha * gain_reduction[i-1] + (1 - alpha) * 1.0
        
        return x * gain_reduction
    
    @staticmethod
    def stereo_enhancer(x, width=0.3):
        """Add stereo width (if mono input, create pseudo-stereo)"""
        if len(x.shape) == 1:  # Mono
            # Create pseudo-stereo with slight delay and filtering
            delayed = np.concatenate([np.zeros(int(0.001 * 44100)), x[:-int(0.001 * 44100)]])
            
            # High-pass the delayed signal slightly
            b, a = signal.butter(1, 0.1, btype='high')
            delayed = signal.filtfilt(b, a, delayed)
            
            # Create stereo
            left = x + delayed * width
            right = x - delayed * width
            
            stereo = np.column_stack([left, right])
            return stereo
        else:  # Already stereo
            return x
    
    @classmethod
    def process_to_electric(cls, audio_data, sr, params):
        """
        Complete processing pipeline to convert acoustic to electric guitar
        """
        gain = params.get('gain', 3.5)
        treble = params.get('treble', 5.0) / 10.0
        presence = params.get('presence', 6.0) / 10.0
        compression = params.get('compression', 4.0) / 10.0
        
        # Ensure mono for processing
        if len(audio_data.shape) > 1:
            audio_data = np.mean(audio_data, axis=1)
        
        # Processing chain (order is important!)
        print("Applying high-pass filter...")
        processed = cls.highpass_filter(audio_data, sr, cutoff=80)
        
        print("Enhancing transients...")
        processed = cls.transient_shaper(processed, attack_gain=1.5 + treble)
        
        print("Applying parametric EQ...")
        processed = cls.parametric_eq(processed, sr, 
                                    low_gain=0.8, 
                                    mid_gain=1.0 + presence * 0.5, 
                                    high_gain=1.0 + treble)
        
        print("Applying tube distortion...")
        processed = cls.waveshape_distortion(processed, gain=gain, mix=0.85)
        
        print("Simulating amplifier...")
        processed = cls.amp_simulation(processed, sr)
        
        print("Simulating speaker cabinet...")
        processed = cls.cabinet_simulation(processed, sr)
        
        print("Applying compression...")
        if compression > 0.1:
            processed = cls.dynamic_compressor(processed, sr, 
                                             threshold=0.7 - compression * 0.3,
                                             ratio=2.0 + compression * 3.0)
        
        print("Adding stereo enhancement...")
        processed = cls.stereo_enhancer(processed, width=0.4)
        
        # Final normalization
        max_val = np.max(np.abs(processed))
        if max_val > 0:
            processed = processed / max_val * 0.95
        
        print("Processing complete!")
        return processed

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    try:
        if 'audio' not in request.files:
            return jsonify({'error': 'No audio file provided'}), 400
        
        file = request.files['audio']
        
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        if file and allowed_file(file.filename):
            # Generate unique filename
            file_id = str(uuid.uuid4())
            filename = secure_filename(f"{file_id}_{file.filename}")
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            
            # Load and validate audio
            try:
                audio_data, sr = librosa.load(filepath, sr=None)
                duration = len(audio_data) / sr
                
                return jsonify({
                    'success': True,
                    'file_id': file_id,
                    'filename': filename,
                    'duration': duration,
                    'sample_rate': sr,
                    'channels': 1 if len(audio_data.shape) == 1 else audio_data.shape[1]
                })
                
            except Exception as e:
                os.remove(filepath)  # Clean up failed file
                return jsonify({'error': f'Invalid audio file: {str(e)}'}), 400
        
        return jsonify({'error': 'File type not allowed'}), 400
        
    except Exception as e:
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500

@app.route('/process', methods=['POST'])
def process_audio():
    try:
        data = request.get_json()
        file_id = data.get('file_id')
        params = data.get('params', {})
        
        if not file_id:
            return jsonify({'error': 'No file ID provided'}), 400
        
        # Find the uploaded file
        uploaded_file = None
        for filename in os.listdir(app.config['UPLOAD_FOLDER']):
            if filename.startswith(file_id):
                uploaded_file = filename
                break
        
        if not uploaded_file:
            return jsonify({'error': 'File not found'}), 404
        
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], uploaded_file)
        
        # Load audio
        print(f"Loading audio from: {filepath}")
        audio_data, sr = librosa.load(filepath, sr=None)
        print(f"Loaded audio: shape={audio_data.shape}, sr={sr}")
        
        # Process audio
        print("Starting electric guitar processing...")
        processed_audio = GuitarProcessor.process_to_electric(audio_data, sr, params)
        
        # Save processed audio
        processed_filename = f"electric_{file_id}.wav"
        processed_filepath = os.path.join(app.config['PROCESSED_FOLDER'], processed_filename)
        
        sf.write(processed_filepath, processed_audio, sr)
        print(f"Processed audio saved to: {processed_filepath}")
        
        return jsonify({
            'success': True,
            'processed_file_id': file_id,
            'processed_filename': processed_filename,
            'message': 'Audio processed successfully!'
        })
        
    except Exception as e:
        print(f"Processing error: {str(e)}")
        return jsonify({'error': f'Processing failed: {str(e)}'}), 500

@app.route('/download/<file_id>')
def download_processed(file_id):
    try:
        processed_filename = f"electric_{file_id}.wav"
        processed_filepath = os.path.join(app.config['PROCESSED_FOLDER'], processed_filename)
        
        if not os.path.exists(processed_filepath):
            return jsonify({'error': 'Processed file not found'}), 404
        
        return send_file(
            processed_filepath,
            as_attachment=True,
            download_name=f"electric_guitar_{datetime.now().strftime('%Y%m%d_%H%M%S')}.wav",
            mimetype='audio/wav'
        )
        
    except Exception as e:
        return jsonify({'error': f'Download failed: {str(e)}'}), 500

@app.route('/cleanup', methods=['POST'])
def cleanup_files():
    """Clean up temporary files"""
    try:
        data = request.get_json()
        file_id = data.get('file_id')
        
        if file_id:
            # Remove original file
            for filename in os.listdir(app.config['UPLOAD_FOLDER']):
                if filename.startswith(file_id):
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            # Remove processed file
            processed_filename = f"electric_{file_id}.wav"
            processed_filepath = os.path.join(app.config['PROCESSED_FOLDER'], processed_filename)
            if os.path.exists(processed_filepath):
                os.remove(processed_filepath)
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'error': f'Cleanup failed: {str(e)}'}), 500

# Error handlers
@app.errorhandler(413)
def too_large(e):
    return jsonify({'error': 'File too large. Maximum size is 50MB.'}), 413

@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Resource not found'}), 404

@app.errorhandler(500)
def internal_error(e):
    return jsonify({'error': 'Internal server error'}), 500

if __name__ == '__main__':
    print("🎸 Guitar Tone Transformer Server Starting...")
    print("📁 Upload folder:", app.config['UPLOAD_FOLDER'])
    print("📁 Processed folder:", app.config['PROCESSED_FOLDER'])
    print("🌐 Server running at: http://localhost:5000")
    
    app.run(debug=True, host='0.0.0.0', port=5000)
