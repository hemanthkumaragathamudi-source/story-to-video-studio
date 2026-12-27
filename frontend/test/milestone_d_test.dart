import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/production_mode_bar.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone D models & constants', () {
    test('expanded camera movements, transitions, VFX, modes & ratios', () {
      expect(kCameraMovements.length, greaterThanOrEqualTo(14));
      expect(kShotTransitions, containsAll(<String>['cut', 'fade', 'crossfade', 'flash_white']));
      expect(kVfxKeys, containsAll(<String>['vignette', 'screen_shake', 'rain']));
      expect(kProductionModes, equals(<String>['free_local', 'free_experimental', 'premium']));
      expect(kAspectRatios, equals(<String>['16:9', '9:16', '1:1']));
    });

    test('Scene, Shot, StudioProject and ImageAsset parse Milestone D fields', () {
      final project = StudioProject.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'title': 'Demo',
        'production_mode': 'free_experimental',
        'aspect_ratio': '9:16',
      });
      expect(project.productionMode, 'free_experimental');
      expect(project.aspectRatio, '9:16');

      final scene = Scene.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'scene_number': 1,
        'title': 'Intro',
        'narration': 'Hi',
        'visual_prompt': 'Neon',
        'camera_angle': 'wide',
        'duration_seconds': 5,
        'keyframe_path': 'storage/projects/demo/keyframes/scene_1.png',
        'keyframe_source': 'mock_placeholder',
        'effects': <String, dynamic>{'vignette': true, 'rain': false},
      });
      expect(scene.keyframeSourceLabel, 'MOCK');
      expect(scene.effects, equals(<String, bool>{'vignette': true}));

      final asset = ImageAsset.fromJson(<String, dynamic>{
        'id': 9,
        'project_id': 'demo',
        'file_path': 'storage/projects/demo/assets/asset_abc.png',
        'original_filename': 'panel.png',
        'source_type': 'panel',
        'width': 1280,
        'height': 720,
        'size_bytes': 2048,
      });
      expect(asset.sourceBadge, 'PANEL');
      expect(asset.dimensionsLabel, '1280x720');
      expect(asset.filename, 'asset_abc.png');

      final usage = UsageSummary.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'count': 2,
        'total_estimated_usd': 0.75,
        'entries': <Map<String, dynamic>>[
          <String, dynamic>{'provider': 'runway', 'estimated_cost_usd': 0.75},
        ],
      });
      expect(usage.totalRequests, 2);
      expect(usage.totalEstimatedCostUsd, 0.75);
      expect(usage.byProvider.length, 1);
    });
  });

  group('Milestone D API client', () {
    test('renderSceneClip surfaces HTTP 402 approval_required with estimate', () async {
      final client = MockClient((req) async {
        expect(req.headers['X-Confirm-Paid'], isNull);
        return http.Response(
          jsonEncode(<String, dynamic>{
            'code': 'approval_required',
            'detail': 'Estimated \$0.25 USD',
            'estimate': <String, dynamic>{
              'provider': 'runway',
              'estimated_usd': 0.25,
              'duration_seconds': 5,
            },
          }),
          402,
        );
      });
      final api = StudioApiClient(client: client);

      await expectLater(
        () => api.renderSceneClip(
          projectId: 'demo',
          sceneNumber: 1,
          runwayKey: 'rk_test',
        ),
        throwsA(
          isA<ApiException>()
              .having((e) => e.isApprovalRequired, 'isApprovalRequired', isTrue)
              .having((e) => e.estimate?['estimated_usd'], 'estimated_usd', 0.25),
        ),
      );
    });
  });

  testWidgets('ProductionModeBar displays mode and ratio chips', (tester) async {
    final client = MockClient((req) async {
      if (req.url.path.endsWith('/render/estimate')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'provider': 'ffmpeg',
            'is_paid': false,
            'approval_required': false,
            'estimated_usd': 0.0,
          }),
          200,
        );
      }
      return http.Response(
        jsonEncode(<String, dynamic>{
          'project_id': 'demo',
          'total_requests': 0,
          'total_estimated_cost_usd': 0.0,
          'by_provider': <dynamic>[],
        }),
        200,
      );
    });
    final api = StudioApiClient(client: client);
    final project = StudioProject(
      id: 'demo',
      title: 'Demo',
      createdAt: DateTime(2026),
    );

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ProductionModeBar(
            api: api,
            project: project,
            surfaceColor: Colors.black,
            subtleColor: Colors.grey.shade900,
            borderColor: Colors.grey.shade700,
            inkColor: Colors.white,
            secondaryColor: Colors.grey.shade300,
            mutedColor: Colors.grey.shade500,
            onProjectUpdated: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Free Local'), findsOneWidget);
    expect(find.text('Free Experimental'), findsOneWidget);
    expect(find.text('Premium (Paid)'), findsOneWidget);
    expect(find.text('16:9'), findsOneWidget);
    expect(find.text('9:16'), findsOneWidget);
    expect(find.text('Est: \$0.00 (ffmpeg)'), findsOneWidget);
  });
}
