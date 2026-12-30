import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/services/api_key_storage.dart';
import 'package:frontend/settings_page.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _FakeApiKeyStorage extends ApiKeyStorage {
  String? _backendUrl;
  final Map<ApiKeyProvider, String> _keys = <ApiKeyProvider, String>{};

  @override
  Future<Map<ApiKeyProvider, String>> loadAll() async {
    return <ApiKeyProvider, String>{
      for (final p in ApiKeyProvider.values) p: _keys[p] ?? '',
    };
  }

  @override
  Future<void> saveKey(ApiKeyProvider provider, String value) async {
    final t = value.trim();
    if (t.isEmpty) {
      _keys.remove(provider);
    } else {
      _keys[provider] = t;
    }
  }

  @override
  Future<void> clearKey(ApiKeyProvider provider) async {
    _keys.remove(provider);
  }

  @override
  Future<String?> loadBackendUrl() async => _backendUrl;

  @override
  Future<void> saveBackendUrl(String url) async {
    _backendUrl = url.trim();
  }

  @override
  Future<void> clearBackendUrl() async {
    _backendUrl = null;
  }
}

void main() {
  test('normalizeBackendUrl and validateBackendUrl handle valid/invalid inputs', () {
    expect(kDefaultBackendUrl, 'http://127.0.0.1:8000');
    expect(normalizeBackendUrl('http://127.0.0.1:8010/'), 'http://127.0.0.1:8010');
    expect(normalizeBackendUrl(' https://studio.local:9000/// '), 'https://studio.local:9000');
    expect(validateBackendUrl('http://localhost:8000'), isNull);
    expect(validateBackendUrl(''), isNotNull);
    expect(validateBackendUrl('ftp://127.0.0.1:8000'), isNotNull);
    expect(validateBackendUrl('http://bad host:8000'), isNotNull);
    expect(validateBackendUrl('not-a-url'), isNotNull);
  });

  testWidgets(
      'SettingsPage saves backend URL, tests health, clears cache with confirmation at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final storage = _FakeApiKeyStorage();
    String? changedUrl;
    var clearCalls = 0;
    var thumbsCount = 2;
    var thumbsBytes = 4096;

    StudioApiClient buildClient(String baseUrl) {
      return StudioApiClient(
        baseUrl: baseUrl,
        client: MockClient((http.Request req) async {
          if (req.url.path == '/health') {
            return http.Response(
              jsonEncode(<String, dynamic>{'status': 'ok', 'provider_mode': 'mock'}),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (req.url.path == '/system/providers/all') {
            return http.Response(
              jsonEncode(<String, dynamic>{'providers': <dynamic>[]}),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (req.method == 'GET' && req.url.path == '/projects/demo/cache') {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'project_id': 'demo',
                'thumbs_files': thumbsCount,
                'thumbs_bytes': thumbsBytes,
                'export_cache_files': 1,
                'export_cache_bytes': 2048,
                'total_bytes': thumbsBytes + 2048,
                'active_jobs_count': 0,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          if (req.method == 'POST' && req.url.path == '/projects/demo/cache/clear') {
            clearCalls += 1;
            thumbsCount = 0;
            thumbsBytes = 0;
            return http.Response(
              jsonEncode(<String, dynamic>{
                'project_id': 'demo',
                'deleted_files': 3,
                'freed_bytes': 6144,
                'remaining_bytes': 0,
                'skipped_files': 0,
              }),
              200,
              headers: const <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response('Not found', 404);
        }),
      );
    }

    await tester.pumpWidget(
      MaterialApp(
        home: SettingsPage(
          themeMode: ThemeMode.dark,
          onThemeModeChanged: (_) {},
          apiKeyStorage: storage,
          currentBackendUrl: 'http://127.0.0.1:8000',
          onBackendUrlChanged: (u) => changedUrl = u,
          activeProjectId: 'demo',
          activeProjectTitle: 'Demo',
          apiClientFactory: buildClient,
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Backend URL save + persistence + normalization
    await tester.ensureVisible(find.widgetWithText(TextField, 'Backend URL'));
    await tester.enterText(
      find.widgetWithText(TextField, 'Backend URL'),
      'http://127.0.0.1:8015/',
    );
    await tester.ensureVisible(find.text('Save URL'));
    await tester.tap(find.text('Save URL'));
    await tester.pumpAndSettle();

    expect(changedUrl, 'http://127.0.0.1:8015');
    expect(await storage.loadBackendUrl(), 'http://127.0.0.1:8015');
    expect(find.textContaining('Saved backend URL: http://127.0.0.1:8015'), findsOneWidget);

    // Health check probe
    await tester.ensureVisible(find.text('Test /health'));
    await tester.tap(find.text('Test /health'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Connected to http://127.0.0.1:8015'), findsOneWidget);

    // Cache info displayed + confirmation dialog required
    expect(find.text('Thumbnails: 2 (4.0 KB)'), findsOneWidget);
    expect(find.text('Total: 6.0 KB'), findsOneWidget);

    await tester.ensureVisible(find.text('Clear Cache'));
    await tester.tap(find.text('Clear Cache'));
    await tester.pumpAndSettle();
    expect(find.text('Clear Regenerable Cache'), findsOneWidget);
    expect(clearCalls, 0);

    // Confirm clear
    await tester.tap(find.widgetWithText(FilledButton, 'Clear Cache'));
    await tester.pumpAndSettle();
    expect(clearCalls, 1);
    expect(find.textContaining('Removed 3 cached file(s)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
