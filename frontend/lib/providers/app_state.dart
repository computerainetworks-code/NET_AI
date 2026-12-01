import 'dart:async';
import 'package:flutter/material.dart';

import '../models/chat_message.dart';
import '../models/quiz_models.dart';
import '../models/video_item.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';
import '../services/speech_service.dart';

class AppState extends ChangeNotifier {
  final SettingsService _settingsService = SettingsService();
  final SpeechService speechService = SpeechService();

  String serverUrl = SettingsService.defaultServerUrl();
  String language = 'en';
  bool ttsEnabled = true;
  bool darkMode = false;

  String? accessToken;
  String? refreshToken;
  String? userEmail;
  bool authInitialized = false;
  bool isAuthLoading = false;
  String? authError;
  String? authNotice;

  bool isSendingChat = false;
  bool isListening = false;
  String listeningStatus = '';

  bool isLoadingQuiz = false;
  String? quizError;
  QuizData? activeQuiz;
  List<QuizAttemptSummary> quizHistory = [];

  bool isLoadingVideos = false;
  bool isGeneratingVideo = false;
  String? videoError;
  VideoItem? activeVideoJob;
  List<VideoItem> videos = [];
  Timer? _pollTimer;

  String? healthSummary;

  final List<ChatMessage> messages = [_welcomeMessage()];

  static ChatMessage _welcomeMessage() => ChatMessage(
        id: 'welcome',
        role: 'assistant',
        content:
            'Welcome to **Net.ai**! I am your cloud Socratic Teaching Assistant for **Computer Networks (NES 312)**.\n\n'
            'Ask me anything about Kurose & Ross, Tanenbaum, subnetting/VLSM, delays, CRC, Dijkstra/Bellman-Ford, or request a diagram or video explanation!',
      );

  bool get isAuthenticated => accessToken != null && accessToken!.isNotEmpty;

  ApiService get api => ApiService(serverUrl, accessToken: accessToken);

  Future<void> initialize() async {
    final loaded = await _settingsService.load();
    serverUrl = loaded['serverUrl'] as String;
    language = loaded['language'] as String;
    ttsEnabled = loaded['ttsEnabled'] as bool;
    darkMode = loaded['darkMode'] as bool;
    accessToken = loaded['accessToken'] as String?;
    refreshToken = loaded['refreshToken'] as String?;
    userEmail = loaded['userEmail'] as String?;
    authInitialized = true;
    await speechService.initTts(language);
    notifyListeners();

    if (isAuthenticated) {
      await Future.wait([
        loadChatHistory(),
        refreshVideos(),
        loadQuizHistory(),
      ]);
    }
  }

  Future<T> _withAuthRetry<T>(Future<T> Function() action) async {
    try {
      return await action();
    } on UnauthorizedException {
      if (refreshToken != null && refreshToken!.isNotEmpty) {
        try {
          final refreshed = await api.refreshSession(refreshToken!);
          final newTok = refreshed['access_token']?.toString();
          if (newTok != null && newTok.isNotEmpty) {
            accessToken = newTok;
            refreshToken = refreshed['refresh_token']?.toString() ?? refreshToken;
            await _settingsService.saveSession(
              accessToken: accessToken!,
              refreshToken: refreshToken,
              email: userEmail ?? '',
            );
            notifyListeners();
            return await action();
          }
        } catch (_) {}
      }
      await logout();
      rethrow;
    }
  }

  Future<bool> login(String email, String password) async {
    isAuthLoading = true;
    authError = null;
    authNotice = null;
    notifyListeners();

    try {
      final res = await api.login(email: email, password: password);
      accessToken = res['access_token']?.toString();
      refreshToken = res['refresh_token']?.toString();
      userEmail = (res['user'] as Map?)?['email']?.toString() ?? email.trim();
      if (accessToken == null || accessToken!.isEmpty) {
        throw Exception('Server did not return an access token.');
      }
      await _settingsService.saveSession(
        accessToken: accessToken!,
        refreshToken: refreshToken,
        email: userEmail!,
      );
      notifyListeners();
      await Future.wait([
        loadChatHistory(),
        refreshVideos(),
        loadQuizHistory(),
      ]);
      return true;
    } catch (e) {
      authError = e.toString().replaceFirst('Exception: ', '');
      return false;
    } finally {
      isAuthLoading = false;
      notifyListeners();
    }
  }

  Future<bool> signup(String email, String password, String fullName) async {
    isAuthLoading = true;
    authError = null;
    authNotice = null;
    notifyListeners();

    try {
      final res = await api.signup(email: email, password: password, fullName: fullName);
      if (res['email_confirmation_required'] == true || res['access_token'] == null) {
        authNotice = 'Account created! Please check your email to confirm, then log in.';
        return false;
      }
      accessToken = res['access_token']?.toString();
      refreshToken = res['refresh_token']?.toString();
      userEmail = (res['user'] as Map?)?['email']?.toString() ?? email.trim();
      await _settingsService.saveSession(
        accessToken: accessToken!,
        refreshToken: refreshToken,
        email: userEmail!,
      );
      notifyListeners();
      await Future.wait([loadChatHistory(), refreshVideos(), loadQuizHistory()]);
      return true;
    } catch (e) {
      authError = e.toString().replaceFirst('Exception: ', '');
      return false;
    } finally {
      isAuthLoading = false;
      notifyListeners();
    }
  }

  Future<void> logout() async {
    _pollTimer?.cancel();
    accessToken = null;
    refreshToken = null;
    userEmail = null;
    activeQuiz = null;
    quizHistory = [];
    videos = [];
    messages
      ..clear()
      ..add(_welcomeMessage());
    await speechService.stopSpeaking();
    await _settingsService.clearSession();
    notifyListeners();
  }

  Future<void> setServerUrl(String url) async {
    serverUrl = url.trim();
    await _settingsService.saveServerUrl(serverUrl);
    notifyListeners();
  }

  Future<void> setLanguage(String lang) async {
    language = lang;
    await _settingsService.saveLanguage(lang);
    await speechService.initTts(lang);
    notifyListeners();
  }

  Future<void> setTtsEnabled(bool enabled) async {
    ttsEnabled = enabled;
    if (!enabled) await speechService.stopSpeaking();
    await _settingsService.saveTtsEnabled(enabled);
    notifyListeners();
  }

  Future<void> setDarkMode(bool dark) async {
    darkMode = dark;
    await _settingsService.saveDarkMode(dark);
    notifyListeners();
  }

  Future<String> testConnection() async {
    try {
      final info = await api.checkHealth();
      healthSummary =
          'Connected (${info['fast_model']}) — ${info['knowledge_chunks']} pgvector chunks';
      notifyListeners();
      return healthSummary!;
    } catch (e) {
      healthSummary = 'Connection failed: $e';
      notifyListeners();
      return healthSummary!;
    }
  }

  Future<void> loadChatHistory() async {
    if (!isAuthenticated) return;
    try {
      final hist = await _withAuthRetry(() => api.fetchChatHistory());
      messages
        ..clear()
        ..add(_welcomeMessage())
        ..addAll(hist);
      notifyListeners();
    } catch (_) {}
  }

  Future<void> sendChatMessage(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty || isSendingChat) return;

    final userMsg = ChatMessage(
      id: DateTime.now().microsecondsSinceEpoch.toString(),
      role: 'user',
      content: trimmed,
    );
    final historySnapshot = messages
        .where((m) => m.id != 'welcome' && !m.isError)
        .toList();

    final assistantId = 'asst_${DateTime.now().microsecondsSinceEpoch}';
    messages.add(userMsg);
    messages.add(ChatMessage(id: assistantId, role: 'assistant', content: ''));
    isSendingChat = true;
    notifyListeners();

    final buf = StringBuffer();
    List<SourceCitation> finalSources = [];
    List<String> finalImages = [];
    List<String> finalVideos = [];
    bool cached = false;

    try {
      await for (final evt in api.streamChat(
        message: trimmed,
        history: historySnapshot,
        language: language,
      )) {
        if (evt.event == 'token') {
          buf.write(evt.data['text']?.toString() ?? '');
          _updateAssistantMessage(assistantId, content: buf.toString());
        } else if (evt.event == 'metadata' || evt.event == 'done') {
          finalSources = (evt.data['sources'] as List<dynamic>? ?? [])
              .map((e) => SourceCitation.fromJson(e as Map<String, dynamic>))
              .toList();
          finalImages = (evt.data['image_urls'] as List<dynamic>? ?? [])
              .map((e) => api.resolveUrl(e.toString()))
              .toList();
          finalVideos = (evt.data['video_urls'] as List<dynamic>? ?? [])
              .map((e) => api.resolveUrl(e.toString()))
              .toList();
          cached = evt.data['cached'] == true;
          final finalText = evt.data['answer']?.toString() ?? buf.toString();
          _updateAssistantMessage(
            assistantId,
            content: finalText.isNotEmpty ? finalText : buf.toString(),
            sources: finalSources,
            imageUrls: finalImages,
            videoUrls: finalVideos,
            cached: cached,
          );
        } else if (evt.event == 'error') {
          throw ApiBusyException(
            evt.data['detail']?.toString() ?? 'Server is busy, please try again.',
          );
        }
      }

      final spokenText = messages.lastWhere((m) => m.id == assistantId).content;
      if (ttsEnabled && spokenText.isNotEmpty) {
        await speechService.speak(spokenText, language);
      }
    } on UnauthorizedException {
      // Attempt silent refresh once and re-run cleanly
      try {
        await _withAuthRetry(() async {});
        messages.removeWhere((m) => m.id == assistantId || m.id == userMsg.id);
        isSendingChat = false;
        await sendChatMessage(trimmed);
        return;
      } catch (e) {
        _updateAssistantMessage(assistantId, content: e.toString(), isError: true);
      }
    } on ApiBusyException catch (e) {
      _updateAssistantMessage(
        assistantId,
        content: '⏳ **Busy:** ${e.message}',
        isError: true,
      );
    } catch (e) {
      _updateAssistantMessage(
        assistantId,
        content: 'Could not complete request:\n\n`$e`',
        isError: true,
      );
    } finally {
      isSendingChat = false;
      notifyListeners();
    }
  }

  void _updateAssistantMessage(
    String id, {
    String? content,
    List<SourceCitation>? sources,
    List<String>? imageUrls,
    List<String>? videoUrls,
    bool? isError,
    bool? cached,
  }) {
    final idx = messages.indexWhere((m) => m.id == id);
    if (idx != -1) {
      messages[idx] = messages[idx].copyWith(
        content: content,
        sources: sources,
        imageUrls: imageUrls,
        videoUrls: videoUrls,
        isError: isError,
        cached: cached,
      );
      notifyListeners();
    }
  }

  Future<void> clearChat() async {
    messages
      ..clear()
      ..add(_welcomeMessage());
    await speechService.stopSpeaking();
    notifyListeners();
    try {
      await _withAuthRetry(() => api.clearChatHistory());
    } catch (_) {}
  }

  // ---- Quiz ----

  Future<void> generateQuiz({
    required String topic,
    required int numQuestions,
    required String difficulty,
    required List<String> questionTypes,
  }) async {
    isLoadingQuiz = true;
    quizError = null;
    notifyListeners();

    try {
      activeQuiz = await _withAuthRetry(
        () => api.generateQuiz(
          topic: topic,
          numQuestions: numQuestions,
          difficulty: difficulty,
          questionTypes: questionTypes,
          language: language,
        ),
      );
    } catch (e) {
      quizError = e.toString();
    } finally {
      isLoadingQuiz = false;
      notifyListeners();
    }
  }

  Future<void> submitQuizScore({
    required Map<int, String> answers,
    required int score,
  }) async {
    final attemptId = activeQuiz?.attemptId;
    if (attemptId == null || activeQuiz == null) return;
    try {
      final strMap = answers.map((k, v) => MapEntry(k.toString(), v));
      await _withAuthRetry(
        () => api.submitQuizScore(
          attemptId: attemptId,
          answers: strMap,
          score: score,
          totalQuestions: activeQuiz!.questions.length,
        ),
      );
      await loadQuizHistory();
    } catch (_) {}
  }

  Future<void> loadQuizHistory() async {
    if (!isAuthenticated) return;
    try {
      quizHistory = await _withAuthRetry(() => api.fetchQuizHistory());
      notifyListeners();
    } catch (_) {}
  }

  // ---- Async Video Background Jobs ----

  Future<void> refreshVideos() async {
    if (!isAuthenticated) return;
    isLoadingVideos = true;
    videoError = null;
    notifyListeners();

    try {
      videos = await _withAuthRetry(() => api.fetchVideos());
    } catch (e) {
      videoError = e.toString();
    } finally {
      isLoadingVideos = false;
      notifyListeners();
    }
  }

  Future<VideoItem?> startVideoJob(String topic) async {
    isGeneratingVideo = true;
    videoError = null;
    notifyListeners();

    try {
      final job = await _withAuthRetry(
        () => api.createVideoJob(topic: topic, language: language),
      );
      activeVideoJob = job;
      _startPollingJob(job.id);
      return job;
    } catch (e) {
      videoError = e.toString();
      isGeneratingVideo = false;
      notifyListeners();
      return null;
    }
  }

  void _startPollingJob(String jobId) {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(seconds: 3), (timer) async {
      try {
        final updated = await _withAuthRetry(() => api.getVideoJob(jobId));
        activeVideoJob = updated;
        if (updated.isDone || updated.isFailed) {
          timer.cancel();
          isGeneratingVideo = false;
          if (updated.isFailed) {
            videoError = updated.errorMessage ?? 'Video generation failed.';
          }
          await refreshVideos();
        }
        notifyListeners();
      } catch (e) {
        timer.cancel();
        isGeneratingVideo = false;
        videoError = e.toString();
        notifyListeners();
      }
    });
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    speechService.dispose();
    super.dispose();
  }
}
