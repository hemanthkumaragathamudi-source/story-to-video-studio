import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/video_prepare_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('stagedClipFileUrl builds encoded read-only file URL', () {
    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000');
    expect(
      api.stagedClipFileUrl('demo project', 2),
      'http://127.0.0.1:8000/projects/demo%20project/scenes/2/staged-clip/file',
    );
  });

  testWidgets(
      'Staged clip banner displays metadata, previews, accepts, and confirms reject at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    var acceptCalls = 0;
    var rejectCalls = 0;
    var changedCalls = 0;
    StagedClipInfo? previewed;

    final stagedInfo = <String, dynamic>{
      'exists': true,
      'scene_number': 1,
      'filename': 'scene_1_abc12345.mp4',
      'size_bytes': 153600,
      'provider': 'runway',
      'model': 'gen4_turbo',
      'estimated_cost_usd': 0.25,
      'duration_seconds': 5.0,
      'task_id': 'task-1',
    };

    final mockClient = MockClient((http.Request req) async {
      if (req.method == 'GET' && req.url.path.endsWith('/scenes/1/staged-clip')) {
        return http.Response(
          jsonEncode(stagedInfo),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'POST' && req.url.path.endsWith('/scenes/1/staged-clip/accept')) {
        acceptCalls += 1;
        return http.Response(
          jsonEncode(<String, dynamic>{'accepted': true, 'scene_number': 1}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (req.method == 'DELETE' && req.url.path.endsWith('/scenes/1/staged-clip')) {
        rejectCalls += 1;
        return http.Response(
          jsonEncode(<String, dynamic>{'rejected': true, 'scene_number': 1, 'removed_files': 2}),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });

    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);

    // 1. Verify banner metadata, Preview callback, and Accept action
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: VideoPreparePanel(
              api: api,
              projectId: 'demo',
              sceneId: 10,
              sceneNumber: 1,
              surfaceColor: Colors.white,
              subtleColor: Colors.black12,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
              onPreviewStaged: (info) => previewed = info,
              onStagedClipChanged: () => changedCalls += 1,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('STAGED CLIP PENDING APPROVAL'), findsOneWidget);
    expect(find.text('provider: runway'), findsOneWidget);
    expect(find.text('model: gen4_turbo'), findsOneWidget);
    expect(find.text('dur: 5.0s'), findsOneWidget);
    expect(find.text('size: 150.0 KB'), findsOneWidget);
    expect(find.text('est: \$0.25'), findsOneWidget);

    await tester.tap(find.text('Preview'));
    await tester.pumpAndSettle();
    expect(previewed?.filename, 'scene_1_abc12345.mp4');

    await tester.tap(find.text('Accept Clip'));
    await tester.pumpAndSettle();
    expect(acceptCalls, 1);
    expect(changedCalls, 1);
    expect(find.text('STAGED CLIP PENDING APPROVAL'), findsNothing);
    expect(find.textContaining('Accepted staged clip'), findsOneWidget);
    expect(tester.takeException(), isNull);

    // 2. Verify Reject requires confirmation dialog
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: VideoPreparePanel(
              key: const ValueKey<String>('reject-test'),
              api: api,
              projectId: 'demo',
              sceneId: 10,
              sceneNumber: 1,
              surfaceColor: Colors.white,
              subtleColor: Colors.black12,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
              onStagedClipChanged: () => changedCalls += 1,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Reject'));
    await tester.pumpAndSettle();
    expect(find.text('Reject Staged Clip'), findsOneWidget);
    expect(rejectCalls, 0);

    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(rejectCalls, 0);
    expect(find.text('STAGED CLIP PENDING APPROVAL'), findsOneWidget);

    await tester.tap(find.text('Reject'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Reject'));
    await tester.pumpAndSettle();
    expect(rejectCalls, 1);
    expect(changedCalls, 2);
    expect(find.textContaining('Rejected and removed staged clip.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
