import 'package:shared_preferences/shared_preferences.dart';

class SettingsService {
  static const _kServerUrl = 'netai_server_url';
  static const _kLanguage = 'netai_language';
  static const _kTtsEnabled = 'netai_tts_enabled';
  static const _kDarkMode = 'netai_dark_mode';
  static const _kAccessToken = 'netai_access_token';
  static const _kRefreshToken = 'netai_refresh_token';
  static const _kUserEmail = 'netai_user_email';

  /// Public cloud server URL (override at build time with --dart-define=NETAI_SERVER_URL=...)
  static String defaultServerUrl() {
    const defined = String.fromEnvironment('NETAI_SERVER_URL');
    if (defined.isNotEmpty) return defined;
    return 'http://127.0.0.1:8080';
  }

  Future<Map<String, dynamic>> load() async {
    final prefs = await SharedPreferences.getInstance();
    return {
      'serverUrl': prefs.getString(_kServerUrl) ?? defaultServerUrl(),
      'language': prefs.getString(_kLanguage) ?? 'en',
      'ttsEnabled': prefs.getBool(_kTtsEnabled) ?? true,
      'darkMode': prefs.getBool(_kDarkMode) ?? false,
      'accessToken': prefs.getString(_kAccessToken),
      'refreshToken': prefs.getString(_kRefreshToken),
      'userEmail': prefs.getString(_kUserEmail),
    };
  }

  Future<void> saveServerUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kServerUrl, url.trim());
  }

  Future<void> saveLanguage(String lang) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kLanguage, lang);
  }

  Future<void> saveTtsEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kTtsEnabled, enabled);
  }

  Future<void> saveDarkMode(bool dark) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kDarkMode, dark);
  }

  Future<void> saveSession({
    required String accessToken,
    String? refreshToken,
    required String email,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kAccessToken, accessToken);
    if (refreshToken != null) {
      await prefs.setString(_kRefreshToken, refreshToken);
    }
    await prefs.setString(_kUserEmail, email);
  }

  Future<void> clearSession() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_kAccessToken);
    await prefs.remove(_kRefreshToken);
    await prefs.remove(_kUserEmail);
  }
}
