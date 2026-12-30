import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/video_prepare_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('kVideoPrepareProviders keeps ffmpeg default and includes veo', () {
    expect(kVideoPrepareProviders.first, 'ffmpeg');
    expect(kVideoPrepareProviders, containsAll(<String>['ffmpeg', 'mock', 'runway', 'veo']));
  });

  test('VideoCapabilities parses optional Stage C2 Veo fields safely', () {
    final veoCaps = VideoCapabilities.fromJson(<String, dynamic>{
      'supports_text_to_video': true,
      'supports_image_to_video': true,
      'supports_multi_reference': true,
      'max_reference_images': 3,
      'supports_character_identity': true,
      'supports_multiple_characters': false,
      'supports_negative_prompt': false,
      'supports_duration': true,
      'supports_aspect_ratio': true,
      'supports_async_jobs': true,
      'supports_cancellation': false,
      'supported_resolutions': <String>['720p', '1080p'],
      'supports_native_audio': true,
      'supports_last_frame': true,
      'reference_forces_duration': 8,
    });

    expect(veoCaps.supportsMultiReference, isTrue);
    expect(veoCaps.maxReferenceImages, 3);
    expect(veoCaps.supportsCharacterIdentity, isTrue);
    expect(veoCaps.supportsNativeAudio, isTrue);
    expect(veoCaps.supportsLastFrame, isTrue);
    expect(veoCaps.supportedResolutions, <String>['720p', '1080p']);
    expect(veoCaps.referenceForcesDuration, 8);

    // Backward compatibility when Stage C2 keys are omitted
    final legacyCaps = VideoCapabilities.fromJson(<String, dynamic>{
      'supports_image_to_video': true,
    });
    expect(legacyCaps.supportedResolutions, isEmpty);
    expect(legacyCaps.supportsNativeAudio, isFalse);
    expect(legacyCaps.supportsLastFrame, isFalse);
    expect(legacyCaps.referenceForcesDuration, isNull);

    // Safe handling of null / string-encoded optional values
    final messyCaps = VideoCapabilities.fromJson(<String, dynamic>{
      'supported_resolutions': null,
      'reference_forces_duration': '8',
    });
    expect(messyCaps.supportedResolutions, isEmpty);
    expect(messyCaps.referenceForcesDuration, 8);
  });

  testWidgets(
      'VideoPreparePanel offers veo, shows honest badges/cost/guards at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final calledPaths = <String>[];
    String? sentProviderId;

    final mockClient = MockClient((http.Request request) async {
      calledPaths.add('${request.method} ${request.url.path}');
      if (request.method == 'POST' &&
          request.url.path.endsWith('/scenes/7/video/prepare')) {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        sentProviderId = body['provider_id']?.toString();
        return http.Response(
          jsonEncode(<String, dynamic>{
            'scene_id': 7,
            'provider_id': 'veo',
            'capabilities': <String, dynamic>{
              'supports_text_to_video': true,
              'supports_image_to_video': true,
              'supports_multi_reference': true,
              'max_reference_images': 3,
              'supports_character_identity': true,
              'supports_multiple_characters': false,
              'supports_negative_prompt': false,
              'supported_resolutions': <String>['720p', '1080p'],
              'supports_native_audio': true,
              'supports_last_frame': true,
              'reference_forces_duration': 8,
            },
            'request_preview': <String, dynamic>{
              'prompt_text': 'Sora on rooftop',
              'reference_image_paths': <String>['sora_face.png', 'sora_outfit.png'],
            },
            'validation': <String, dynamic>{
              'valid': true,
              'errors': <String>[],
              'warnings': <String>[
                'Provider veo forces duration to 8s when reference images are attached (requested 5s).',
              ],
            },
            'estimated_cost_usd': 3.2,
            'requires_paid_approval': true,
            'offline_mode': true,
            'blocked_by_offline': true,
            'blocked_by_production_mode': true,
            'would_exceed_budget': true,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });

    final api =
        StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: VideoPreparePanel(
              api: api,
              projectId: 'demo',
              sceneId: 7,
              initiallyExpanded: true,
              defaultDurationSeconds: 5,
              surfaceColor: Colors.white,
              subtleColor: Colors.black12,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
              onRenderLocal: () {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Default provider is local ffmpeg
    expect(find.text('ffmpeg'), findsOneWidget);

    // Open provider dropdown and select veo
    await tester.tap(find.text('ffmpeg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('veo').last);
    await tester.pumpAndSettle();

    // Pre-run honest Veo note is visible
    expect(find.textContaining('Veo 3.1 (BYOK X-Gemini-Key)'), findsOneWidget);

    // Run dry-run prepare
    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();

    expect(sentProviderId, 'veo');
    expect(calledPaths, <String>['POST /projects/demo/scenes/7/video/prepare']);

    // Capability badges
    expect(find.text('multi-ref: yes'), findsOneWidget);
    expect(find.text('identity: yes'), findsOneWidget);
    expect(find.text('max refs: 3'), findsOneWidget);
    expect(find.text('native audio: yes'), findsOneWidget);
    expect(find.text('last frame: yes'), findsOneWidget);
    expect(find.text('res: 720p/1080p'), findsOneWidget);
    expect(find.text('forces 8s w/ refs'), findsOneWidget);

    // Cost & guardrail badges
    expect(find.text('est: \$3.20'), findsOneWidget);
    expect(find.text('requires paid approval'), findsOneWidget);
    expect(find.text('blocked: offline'), findsOneWidget);
    expect(find.text('blocked: mode'), findsOneWidget);
    expect(find.text('blocked: budget'), findsOneWidget);

    // Duration & guard summary lines
    expect(find.textContaining('forces 8s when reference images are attached'), findsOneWidget);
    expect(find.textContaining('paid approval required'), findsOneWidget);
    expect(find.textContaining('exceeds project budget'), findsOneWidget);
    expect(find.textContaining('WARN: Provider veo forces duration to 8s'), findsOneWidget);

    // Dry-run never triggers live render
    expect(calledPaths.any((p) => p.contains('/render')), isFalse);
    expect(tester.takeException(), isNull);
  });
}
