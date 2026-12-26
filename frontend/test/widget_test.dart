import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/dashboard_page.dart';
import 'package:frontend/main.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void _useDesktopViewport(WidgetTester tester) {
  tester.view.physicalSize = const Size(1280, 800);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets('StoryToVideoApp renders studio shell cleanly', (
    WidgetTester tester,
  ) async {
    _useDesktopViewport(tester);

    await tester.pumpWidget(const StoryToVideoApp());
    await tester.pump();

    expect(find.text('STORY TO VIDEO STUDIO'), findsOneWidget);
    expect(find.byIcon(Icons.settings_outlined), findsOneWidget);
    expect(find.text('Create Project'), findsOneWidget);
  });

  testWidgets('DashboardPage shows mocked online backend and FFmpeg status', (
    WidgetTester tester,
  ) async {
    _useDesktopViewport(tester);

    final mockClient = MockClient((http.Request request) async {
      switch (request.url.path) {
        case '/health':
          return http.Response(
            jsonEncode(<String, String>{
              'status': 'ok',
              'provider_mode': 'mock',
            }),
            200,
          );
        case '/system/ffmpeg':
          return http.Response(
            jsonEncode(<String, bool>{'ffmpeg_available': true}),
            200,
          );
        case '/audio/voices':
          return http.Response(
            jsonEncode(<String, dynamic>{
              'voices': <Map<String, String>>[
                <String, String>{
                  'id': 'en-US-AndrewNeural',
                  'label': 'Andrew — Male, US',
                  'gender': 'male',
                  'locale': 'en-US',
                },
              ],
            }),
            200,
          );
        case '/projects':
          return http.Response(jsonEncode(<dynamic>[]), 200);
        default:
          return http.Response(
            jsonEncode(<String, String>{'detail': 'Not found'}),
            404,
          );
      }
    });

    final apiClient = StudioApiClient(client: mockClient);
    addTearDown(apiClient.dispose);

    await tester.pumpWidget(
      MaterialApp(
        home: DashboardPage(apiClient: apiClient),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Backend: Online'), findsOneWidget);
    expect(find.text('mode: mock'), findsOneWidget);
    expect(find.text('FFmpeg: Ready'), findsOneWidget);
  });
}
