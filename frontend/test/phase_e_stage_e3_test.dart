import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/video_prepare_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('kRunwayModels defaults to gen4_turbo and StagedClipInfo parses safely', () {
    expect(kRunwayModels.first, 'gen4_turbo');
    expect(kRunwayModels, containsAll(<String>['gen4_turbo', 'gen4.5']));

    final info = StagedClipInfo.fromJson(<String, dynamic>{
      'exists': true,
      'scene_number': 3,
      'filename': 'scene_3_abcd1234.mp4',
      'size_bytes': 204800,
      'provider': 'runway',
      'model': 'gen4_turbo',
      'estimated_cost_usd': 0.25,
      'duration_seconds': 5.0,
      'task_id': 'task-1',
    });
    expect(info.exists, isTrue);
    expect(info.sceneNumber, 3);
    expect(info.model, 'gen4_turbo');
    expect(info.estimatedCostUsd, 0.25);
    expect(info.sizeBytes, 204800);
  });

  testWidgets(
      'VideoPreparePanel shows Runway model selector (gen4_turbo default -> gen4.5) with zero overflow at 800x600',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final sentModels = <String?>[];
    final mockClient = MockClient((http.Request req) async {
      if (req.method == 'POST' && req.url.path.endsWith('/scenes/4/video/prepare')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        final model = body['model']?.toString();
        sentModels.add(model);
        final cost = model == 'gen4.5' ? 0.60 : 0.25;
        return http.Response(
          jsonEncode(<String, dynamic>{
            'scene_id': 4,
            'provider_id': 'runway',
            'model': model ?? 'gen4_turbo',
            'capabilities': <String, dynamic>{
              'supports_image_to_video': true,
              'supports_multi_reference': false,
              'max_reference_images': 1,
            },
            'request_preview': <String, dynamic>{
              'prompt_text': 'Bridge',
              'reference_image_paths': <String>[],
            },
            'validation': <String, dynamic>{
              'valid': true,
              'errors': <String>[],
              'warnings': <String>[],
            },
            'estimated_cost_usd': cost,
            'requires_paid_approval': true,
            'blocked_by_offline': false,
            'blocked_by_production_mode': true,
            'would_exceed_budget': false,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });

    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: VideoPreparePanel(
              api: api,
              projectId: 'demo',
              sceneId: 4,
              initiallyExpanded: true,
              defaultDurationSeconds: 5,
              surfaceColor: Colors.white,
              subtleColor: Colors.black12,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Select runway provider
    await tester.tap(find.text('ffmpeg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('runway').last);
    await tester.pumpAndSettle();

    // Default model is cost-safe gen4_turbo
    expect(find.text('gen4_turbo'), findsOneWidget);

    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();
    expect(sentModels.last, 'gen4_turbo');
    expect(find.text('model: gen4_turbo'), findsOneWidget);
    expect(find.text('est: \$0.25'), findsOneWidget);

    // Switch model to gen4.5
    await tester.tap(find.text('gen4_turbo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('gen4.5').last);
    await tester.pumpAndSettle();

    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();
    expect(sentModels.last, 'gen4.5');
    expect(find.text('model: gen4.5'), findsOneWidget);
    expect(find.text('est: \$0.60'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
