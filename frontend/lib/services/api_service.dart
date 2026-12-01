import 'dart:async';
import 'dart:convert';
import 'package:http/http.dart' as http;

import '../models/chat_message.dart';
import '../models/quiz_models.dart';
import '../models/video_item.dart';

class ApiBusyException implements Exception {
  final String message;
  ApiBusyException(this.message);
  @override
  String toString() => message;
}

class UnauthorizedException implements Exception {
  final String message;
  UnauthorizedException(this.message);
  @override
  String toString() => message;
}

class SseEvent {
  final String event;
  final Map<String, dynamic> data;
  SseEvent(this.event, this.data);
}

class ApiService {
  final String baseUrl;
  final String? accessToken;

  ApiService(String rawUrl, {this.accessToken})
      : baseUrl = rawUrl.trim().replaceAll(RegExp(r'/+$'), '');

  String resolveUrl(String pathOrUrl) {
    if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
      return pathOrUrl;
    }
    final cleanPath = pathOrUrl.startsWith('/') ? pathOrUrl : '/$pathOrUrl';
    return '$baseUrl$cleanPath';
  }

  Map<String, String> _headers({bool jsonBody = true}) {
    final headers = <String, String>{};
    if (jsonBody) headers['Content-Type'] = 'application/json';
    if (accessToken != null && accessToken!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $accessToken';
    }
    return headers;
  }

  void _checkHttpStatus(int statusCode, String body) {
    if (statusCode == 401) {
      throw UnauthorizedException('Session expired. Please log in again.');
    }
    if (statusCode == 429 || statusCode == 503) {
      final detail = _extractError(body);
      throw ApiBusyException(
        detail.isNotEmpty
            ? detail
            : 'Net.ai is busy due to high demand. Please wait a moment and try again.',
      );
    }
    if (statusCode >= 400) {
      throw Exception('Request failed ($statusCode): ${_extractError(body)}');
    }
  }

  Future<Map<String, dynamic>> checkHealth() async {
    final resp = await http
        .get(Uri.parse('$baseUrl/health'))
        .timeout(const Duration(seconds: 10));
    _checkHttpStatus(resp.statusCode, resp.body);
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  // ---- Auth ----

  Future<Map<String, dynamic>> signup({
    required String email,
    required String password,
    String fullName = '',
  }) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/auth/signup'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'email': email,
            'password': password,
            'full_name': fullName,
          }),
        )
        .timeout(const Duration(seconds: 20));
    _checkHttpStatus(resp.statusCode, resp.body);
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> login({
    required String email,
    required String password,
  }) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/auth/login'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'email': email, 'password': password}),
        )
        .timeout(const Duration(seconds: 20));
    _checkHttpStatus(resp.statusCode, resp.body);
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> refreshSession(String refreshToken) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/auth/refresh'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'refresh_token': refreshToken}),
        )
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  // ---- Chat History & SSE Streaming ----

  Future<List<ChatMessage>> fetchChatHistory() async {
    final resp = await http
        .get(Uri.parse('$baseUrl/chat/history'), headers: _headers(jsonBody: false))
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
    final data = jsonDecode(resp.body) as Map<String, dynamic>;
    final list = data['messages'] as List<dynamic>? ?? [];
    return list
        .map((e) => ChatMessage.fromServerJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<void> clearChatHistory() async {
    final resp = await http
        .delete(Uri.parse('$baseUrl/chat/history'), headers: _headers(jsonBody: false))
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
  }

  Stream<SseEvent> streamChat({
    required String message,
    required List<ChatMessage> history,
    required String language,
  }) async* {
    final client = http.Client();
    try {
      final request = http.Request('POST', Uri.parse('$baseUrl/chat/stream'))
        ..headers.addAll(_headers())
        ..headers['Accept'] = 'text/event-stream'
        ..body = jsonEncode({
          'message': message,
          'history': history.map((m) => m.toHistoryTurn()).toList(),
          'language': language,
        });

      final streamedResp = await client.send(request).timeout(const Duration(seconds: 120));
      if (streamedResp.statusCode >= 400) {
        final bodyText = await streamedResp.stream.bytesToString();
        _checkHttpStatus(streamedResp.statusCode, bodyText);
      }

      String currentEvent = 'message';
      final dataBuf = StringBuffer();

      await for (final line in streamedResp.stream
          .transform(utf8.decoder)
          .transform(const LineSplitter())) {
        if (line.isEmpty) {
          if (dataBuf.isNotEmpty) {
            final raw = dataBuf.toString().trim();
            dataBuf.clear();
            try {
              final decoded = jsonDecode(raw) as Map<String, dynamic>;
              yield SseEvent(currentEvent, decoded);
            } catch (_) {}
          }
          currentEvent = 'message';
        } else if (line.startsWith('event:')) {
          currentEvent = line.substring(6).trim();
        } else if (line.startsWith('data:')) {
          dataBuf.writeln(line.substring(5).trim());
        }
      }
    } finally {
      client.close();
    }
  }

  // ---- Audio Transcription ----

  Future<String> transcribeAudio({
    required String filePath,
    required String language,
  }) async {
    final request = http.MultipartRequest('POST', Uri.parse('$baseUrl/transcribe'))
      ..headers.addAll(_headers(jsonBody: false))
      ..fields['language'] = language
      ..files.add(await http.MultipartFile.fromPath('file', filePath));

    final streamed = await request.send().timeout(const Duration(seconds: 60));
    final resp = await http.Response.fromStream(streamed);
    _checkHttpStatus(resp.statusCode, resp.body);
    final data = jsonDecode(resp.body) as Map<String, dynamic>;
    return data['text']?.toString() ?? '';
  }

  // ---- Quiz ----

  Future<QuizData> generateQuiz({
    required String topic,
    required int numQuestions,
    required String difficulty,
    required List<String> questionTypes,
    required String language,
  }) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/quiz'),
          headers: _headers(),
          body: jsonEncode({
            'topic': topic,
            'num_questions': numQuestions,
            'difficulty': difficulty,
            'question_types': questionTypes,
            'language': language,
          }),
        )
        .timeout(const Duration(seconds: 90));
    _checkHttpStatus(resp.statusCode, resp.body);
    return QuizData.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
  }

  Future<void> submitQuizScore({
    required String attemptId,
    required Map<String, String> answers,
    required int score,
    required int totalQuestions,
  }) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/quiz/submit'),
          headers: _headers(),
          body: jsonEncode({
            'attempt_id': attemptId,
            'answers': answers,
            'score': score,
            'total_questions': totalQuestions,
          }),
        )
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
  }

  Future<List<QuizAttemptSummary>> fetchQuizHistory() async {
    final resp = await http
        .get(Uri.parse('$baseUrl/quiz/history'), headers: _headers(jsonBody: false))
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
    final data = jsonDecode(resp.body) as Map<String, dynamic>;
    final list = data['attempts'] as List<dynamic>? ?? [];
    return list
        .map((e) => QuizAttemptSummary.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  // ---- Background Video Jobs ----

  Future<VideoItem> createVideoJob({
    required String topic,
    required String language,
  }) async {
    final resp = await http
        .post(
          Uri.parse('$baseUrl/video'),
          headers: _headers(),
          body: jsonEncode({'topic': topic, 'language': language}),
        )
        .timeout(const Duration(seconds: 20));
    _checkHttpStatus(resp.statusCode, resp.body);
    return VideoItem.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
  }

  Future<VideoItem> getVideoJob(String jobId) async {
    final resp = await http
        .get(Uri.parse('$baseUrl/video/$jobId'), headers: _headers(jsonBody: false))
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
    return VideoItem.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
  }

  Future<List<VideoItem>> fetchVideos() async {
    final resp = await http
        .get(Uri.parse('$baseUrl/videos'), headers: _headers(jsonBody: false))
        .timeout(const Duration(seconds: 15));
    _checkHttpStatus(resp.statusCode, resp.body);
    final data = jsonDecode(resp.body) as Map<String, dynamic>;
    final list = data['videos'] as List<dynamic>? ?? [];
    return list
        .map((e) => VideoItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  String _extractError(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map && decoded['detail'] != null) {
        return decoded['detail'].toString();
      }
    } catch (_) {}
    return body;
  }
}
