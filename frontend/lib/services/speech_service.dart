import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'api_service.dart';

/// Cross-platform Speech-to-Text + Text-to-Speech controller.
/// Uses `speech_to_text` where natively supported (Android), and seamlessly
/// falls back to recording WAV audio + backend `/transcribe` on desktop (Linux/Windows).
class SpeechService {
  final SpeechToText _stt = SpeechToText();
  final FlutterTts _tts = FlutterTts();
  final AudioRecorder _recorder = AudioRecorder();

  bool _sttInitialized = false;
  bool _sttAvailable = false;
  bool _usingFallbackRecorder = false;
  String? _pendingRecordingPath;

  Future<void> initTts(String language) async {
    try {
      await _tts.setLanguage(language == 'ar' ? 'ar-SA' : 'en-US');
      await _tts.setSpeechRate(0.5);
      await _tts.setPitch(1.0);
    } catch (e) {
      debugPrint('TTS init warning: $e');
    }
  }

  Future<void> speak(String text, String language) async {
    final cleaned = text
        .replaceAll(RegExp(r'```[\s\S]*?```'), ' code block omitted. ')
        .replaceAll(RegExp(r'[*_`#>\[\]]'), ' ')
        .trim();
    if (cleaned.isEmpty) return;

    try {
      await _tts.stop();
      await _tts.setLanguage(language == 'ar' ? 'ar-SA' : 'en-US');
      await _tts.speak(cleaned);
    } catch (e) {
      debugPrint('TTS speak warning: $e');
    }
  }

  Future<void> stopSpeaking() async {
    try {
      await _tts.stop();
    } catch (_) {}
  }

  Future<bool> _ensureMicPermission() async {
    if (!kIsWeb && (Platform.isAndroid || Platform.isIOS)) {
      final status = await Permission.microphone.request();
      return status.isGranted;
    }
    return await _recorder.hasPermission();
  }

  Future<bool> startListening({
    required String language,
    required void Function(String partialOrFinalText) onResult,
    required void Function(String statusMsg) onStatus,
  }) async {
    final granted = await _ensureMicPermission();
    if (!granted) {
      onStatus('Microphone permission denied.');
      return false;
    }

    if (!_sttInitialized) {
      _sttInitialized = true;
      try {
        _sttAvailable = await _stt.initialize(
          onError: (err) => debugPrint('STT error: ${err.errorMsg}'),
        );
      } catch (e) {
        debugPrint('Native STT unavailable, will use /transcribe fallback: $e');
        _sttAvailable = false;
      }
    }

    if (_sttAvailable) {
      _usingFallbackRecorder = false;
      final localeId = language == 'ar' ? 'ar_JO' : 'en_US';
      await _stt.listen(
        localeId: localeId,
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
        onResult: (res) {
          onResult(res.recognizedWords);
        },
      );
      onStatus('Listening...');
      return true;
    }

    // Fallback for Linux / Windows desktop: record WAV and send to POST /transcribe
    try {
      final tmpDir = await getTemporaryDirectory();
      final outPath =
          '${tmpDir.path}${Platform.pathSeparator}netai_voice_${DateTime.now().millisecondsSinceEpoch}.wav';
      await _recorder.start(
        const RecordConfig(encoder: AudioEncoder.wav, sampleRate: 16000, numChannels: 1),
        path: outPath,
      );
      _pendingRecordingPath = outPath;
      _usingFallbackRecorder = true;
      onStatus('Recording audio (tap mic again to transcribe)...');
      return true;
    } catch (e) {
      onStatus('Could not start microphone: $e');
      return false;
    }
  }

  Future<String?> stopListening({
    required ApiService api,
    required String language,
  }) async {
    if (_usingFallbackRecorder) {
      _usingFallbackRecorder = false;
      final path = await _recorder.stop();
      final audioPath = path ?? _pendingRecordingPath;
      _pendingRecordingPath = null;
      if (audioPath != null && File(audioPath).existsSync()) {
        try {
          final text = await api.transcribeAudio(filePath: audioPath, language: language);
          return text;
        } finally {
          try {
            File(audioPath).deleteSync();
          } catch (_) {}
        }
      }
      return null;
    } else {
      await _stt.stop();
      return null;
    }
  }

  void dispose() {
    _tts.stop();
    _stt.cancel();
    _recorder.dispose();
  }
}
