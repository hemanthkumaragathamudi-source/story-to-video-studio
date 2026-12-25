import 'package:flutter_secure_storage/flutter_secure_storage.dart';

enum ApiKeyProvider {
  gemini(
    storageKey: 'gemini_api_key',
    label: 'Gemini API Key',
  ),
  groq(
    storageKey: 'groq_api_key',
    label: 'Groq API Key',
  ),
  runway(
    storageKey: 'runway_api_key',
    label: 'Runway API Key',
  ),
  elevenLabs(
    storageKey: 'elevenlabs_api_key',
    label: 'ElevenLabs API Key',
  );

  const ApiKeyProvider({
    required this.storageKey,
    required this.label,
  });

  final String storageKey;
  final String label;
}

class ApiKeyStorage {
  ApiKeyStorage({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  Future<Map<ApiKeyProvider, String>> loadAll() async {
    final result = <ApiKeyProvider, String>{};
    for (final provider in ApiKeyProvider.values) {
      final value = await _storage.read(key: provider.storageKey);
      result[provider] = value ?? '';
    }
    return result;
  }

  Future<void> saveKey(ApiKeyProvider provider, String value) async {
    final trimmed = value.trim();
    if (trimmed.isEmpty) {
      await _storage.delete(key: provider.storageKey);
      return;
    }
    await _storage.write(key: provider.storageKey, value: trimmed);
  }

  Future<void> saveAll(Map<ApiKeyProvider, String> values) async {
    for (final provider in ApiKeyProvider.values) {
      await saveKey(provider, values[provider] ?? '');
    }
  }

  Future<void> clearKey(ApiKeyProvider provider) async {
    await _storage.delete(key: provider.storageKey);
  }

  Future<void> clearAll() async {
    for (final provider in ApiKeyProvider.values) {
      await _storage.delete(key: provider.storageKey);
    }
  }
}
