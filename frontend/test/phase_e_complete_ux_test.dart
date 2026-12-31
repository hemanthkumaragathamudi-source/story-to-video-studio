import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/video_prepare_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  testWidgets(
      'Prompt Override edit/restore, multiple Staged Attempts accept/reject by filename, and Cancel Remote Task at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final sentOverrides = <String?>[];
    String? acceptedFilename;
    String? rejectedFilename;
    String? cancelledTaskId;
    String? sentRunwayKey;

    final attempts = <Map<String, dynamic>>[
      <String, dynamic>{
        'exists': true,
        'scene_number': 1,
        'filename': 'scene_1_new22222.mp4',
        'size_bytes': 204800,
        'provider': 'runway',
        'model': 'gen4_turbo',
        'estimated_cost_usd': 0.25,
        'duration_seconds': 5.0,
        'task_id': 'task_new_2',
      },
      <String, dynamic>{
        'exists': true,
        'scene_number': 1,
        'filename': 'scene_1_old11111.mp4',
        'size_bytes': 153600,
        'provider': 'runway',
        'model': 'gen4.5',
        'estimated_cost_usd': 0.60,
        'duration_seconds': 5.0,
        'task_id': 'task_old_1',
      },
    ];

    final mockClient = MockClient((http.Request req) async {
      if (req.method == 'POST' && req.url.path.endsWith('/scenes/10/video/prepare')) {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        sentOverrides.add(body['prompt_override']?.toString());
        return http.Response(
          jsonEncode(<String, dynamic>{
            'scene_id': 10,
            'provider_id': 'ffmpeg',
            'compiled_prompt': 'Original compiled prompt',
            'prompt_override_used': body.containsKey('prompt_override'),
            'capabilities': <String, dynamic>{
              'supports_image_to_video': true,
              'supports_multi_reference': false,
              'max_reference_images': 0,
            },
            'request_preview': <String, dynamic>{
              'prompt_text': body['prompt_override'] ?? 'Original compiled prompt',
              'reference_image_paths': <String>[],
            },
            'validation': <String, dynamic>{
              'valid': true,
              'errors': <String>[],
              'warnings': <String>[],
            },
            'estimated_cost_usd': 0.0,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'GET' && req.url.path.endsWith('/scenes/1/staged-clips')) {
        return http.Response(
          jsonEncode(<String, dynamic>{'scene_number': 1, 'count': 2, 'attempts': attempts}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'POST' && req.url.path.endsWith('/scenes/1/staged-clip/accept')) {
        acceptedFilename = req.url.queryParameters['filename'];
        return http.Response(
          jsonEncode(<String, dynamic>{'accepted': true, 'accepted_filename': acceptedFilename}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'DELETE' && req.url.path.endsWith('/scenes/1/staged-clip')) {
        rejectedFilename = req.url.queryParameters['filename'];
        return http.Response(
          jsonEncode(<String, dynamic>{'rejected': true, 'rejected_filename': rejectedFilename}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'POST' && req.url.path.contains('/videos/runway/cancel/')) {
        cancelledTaskId = req.url.pathSegments.last;
        sentRunwayKey = req.headers['X-Runway-Key'];
        return http.Response(
          jsonEncode(<String, dynamic>{
            'cancelled': true,
            'task_id': cancelledTaskId,
            'status': 'cancelled',
            'message': 'Cancellation requested for Runway task $cancelledTaskId.',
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
              sceneId: 10,
              sceneNumber: 1,
              initiallyExpanded: true,
              runwayApiKey: 'rk_test_cancel_key',
              surfaceColor: Colors.white,
              subtleColor: Colors.black12,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
              onPreviewStaged: (StagedClipInfo _) {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Multiple attempts header & honest generated-audio notice rendered
    expect(find.textContaining('2 ATTEMPTS'), findsOneWidget);
    expect(find.text('attempt #1 (newest)'), findsOneWidget);
    expect(find.text('attempt #2'), findsOneWidget);
    expect(find.textContaining('does not automatically replace project dialogue'), findsOneWidget);
    expect(find.textContaining('Cancellation may not prevent vendor charges'), findsWidgets);

    // Cancel remote task on newest attempt
    await tester.ensureVisible(find.text('Cancel Remote Task').first);
    await tester.tap(find.text('Cancel Remote Task').first);
    await tester.pumpAndSettle();
    expect(cancelledTaskId, 'task_new_2');
    expect(sentRunwayKey, 'rk_test_cancel_key');

    // Reject older attempt (2nd button) behind confirmation dialog
    await tester.ensureVisible(find.text('Reject').last);
    await tester.tap(find.text('Reject').last);
    await tester.pumpAndSettle();
    expect(find.text('Reject Staged Clip'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Reject'));
    await tester.pumpAndSettle();
    expect(rejectedFilename, 'scene_1_old11111.mp4');

    // Accept remaining newest attempt
    await tester.ensureVisible(find.text('Accept Clip').first);
    await tester.tap(find.text('Accept Clip').first);
    await tester.pumpAndSettle();
    expect(acceptedFilename, 'scene_1_new22222.mp4');

    // Prompt Override edit -> Prepare -> Restore Compiled Prompt -> Prepare
    await tester.ensureVisible(find.text('Prompt Override'));
    await tester.tap(find.text('Prompt Override'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField).last, 'Slow crane up in rain');
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();
    expect(sentOverrides.last, 'Slow crane up in rain');

    await tester.ensureVisible(find.text('Restore Compiled Prompt'));
    await tester.tap(find.text('Restore Compiled Prompt'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();
    expect(sentOverrides.last, isNull);
    expect(tester.takeException(), isNull);
  });
}
