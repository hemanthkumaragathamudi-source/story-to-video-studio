import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/services/api_key_storage.dart';
import 'package:frontend/widgets/provider_health_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone H models & ApiException', () {
    test('ProviderDescriptor, ProviderPingResult & StudioProject parse H fields', () {
      final desc = ProviderDescriptor.fromJson(<String, dynamic>{
        'id': 'runway',
        'domain': 'video',
        'label': 'Runway Gen-4 Turbo',
        'is_paid': true,
        'is_local': false,
        'available': true,
        'requires_key': true,
        'fallback_id': 'ffmpeg',
      });
      expect(desc.domain, 'video');
      expect(desc.fallbackId, 'ffmpeg');
      expect(desc.isPaid, isTrue);

      final project = StudioProject.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'title': 'Demo',
        'offline_mode': 1,
        'budget_limit_usd': 2.5,
      });
      expect(project.offlineMode, isTrue);
      expect(project.budgetLimitUsd, 2.5);

      const ex = ApiException('Over budget', statusCode: 402, code: 'budget_exceeded');
      expect(ex.isBudgetExceeded, isTrue);
      expect(ex.isApprovalRequired, isTrue);
    });
  });

  testWidgets('ProviderHealthPanel loads descriptors and pings safely', (tester) async {
    final client = MockClient((req) async {
      if (req.url.path.endsWith('/system/providers/all')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'providers': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'ffmpeg',
                'domain': 'video',
                'label': 'FFmpeg Local',
                'is_paid': false,
                'is_local': true,
                'available': true,
                'requires_key': false,
                'fallback_id': null,
              },
            ],
          }),
          200,
        );
      }
      if (req.url.path.endsWith('/ping')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'provider_id': 'ffmpeg',
            'available': true,
            'status': 'ready',
            'latency_ms': 4.2,
            'message': 'FFmpeg found on PATH.',
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ProviderHealthPanel(
              api: StudioApiClient(client: client),
              keyValues: const <ApiKeyProvider, String>{},
              surfaceColor: Colors.black,
              subtleColor: Colors.grey.shade900,
              borderColor: Colors.grey.shade700,
              inkColor: Colors.white,
              secondaryColor: Colors.grey.shade300,
              mutedColor: Colors.grey.shade500,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('FFmpeg Local'), findsOneWidget);
    expect(find.text('FREE'), findsOneWidget);

    await tester.tap(find.text('Test'));
    await tester.pumpAndSettle();
    expect(find.textContaining('READY'), findsOneWidget);
  });
}
