import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone A model parsing', () {
    test('Scene parses clip_stale and synced durations', () {
      final scene = Scene.fromJson(<String, dynamic>{
        'id': 10,
        'project_id': 'demo',
        'scene_number': 2,
        'title': 'Showdown',
        'narration': 'Hero: Ready?',
        'visual_prompt': 'anime duel',
        'camera_angle': 'close-up',
        'duration_seconds': 5,
        'clip_path': 'storage/projects/demo/clips/scene_2.mp4',
        'audio_path': 'storage/projects/demo/audio/scene_2.mp3',
        'clip_stale': true,
        'audio_duration_seconds': 8.6,
        'clip_duration_seconds': 6.0,
        'updated_at': '2026-12-26T10:00:00Z',
      });

      expect(scene.clipStale, isTrue);
      expect(scene.audioDurationSeconds, 8.6);
      expect(scene.clipDurationSeconds, 6.0);
      expect(scene.effectiveDurationSeconds, 8.6);
      expect(scene.updatedAt, '2026-12-26T10:00:00Z');
    });

    test('StudioProject parses export_stale and computes totalEffectiveDurationSeconds', () {
      final project = StudioProject.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'title': 'Demo',
        'style': 'anime',
        'created_at': '2026-12-26T08:00:00Z',
        'final_video_path': 'storage/projects/demo/exports/final.mp4',
        'export_stale': 1,
        'export_updated_at': '2026-12-26T09:00:00Z',
        'updated_at': '2026-12-26T09:30:00Z',
      });
      project.scenes.addAll(<Scene>[
        const Scene(
          projectId: 'demo',
          sceneNumber: 1,
          title: 'A',
          narration: 'One',
          visualPrompt: 'P1',
          cameraAngle: 'wide shot',
          durationSeconds: 4,
          audioDurationSeconds: 6.5,
        ),
        const Scene(
          projectId: 'demo',
          sceneNumber: 2,
          title: 'B',
          narration: 'Two',
          visualPrompt: 'P2',
          cameraAngle: 'medium shot',
          durationSeconds: 5,
        ),
      ]);

      expect(project.exportStale, isTrue);
      expect(project.exportUpdatedAt, isNotNull);
      expect(project.updatedAt, isNotNull);
      expect(project.totalEffectiveDurationSeconds, closeTo(11.5, 0.001));
    });

    test('AudioInfo and ExportInfo parse Milestone A metadata', () {
      final audio = AudioInfo.fromJson(<String, dynamic>{
        'status': 'generated',
        'provider': 'edge_tts',
        'message': 'ok',
        'duration_seconds': 4.2,
        'fallback_reason': 'concat failed',
        'speakers_used': <String>['Hero', 'Villain'],
        'lines_count': 2,
      });
      expect(audio.durationSeconds, 4.2);
      expect(audio.fallbackReason, 'concat failed');
      expect(audio.speakersUsed, <String>['Hero', 'Villain']);
      expect(audio.linesCount, 2);

      final exportInfo = ExportInfo.fromJson(<String, dynamic>{
        'status': 'assembled',
        'assembled': true,
        'scenes_included': 1,
        'size_bytes': 12345,
        'message': 'done',
        'duration_seconds': 8.75,
        'segments': <Map<String, dynamic>>[
          <String, dynamic>{
            'scene_number': 1,
            'clip_duration': 6.0,
            'audio_duration': 8.6,
            'extended_by_seconds': 2.75,
            'used_audio': true,
          },
        ],
        'skipped_scenes': <Map<String, dynamic>>[
          <String, dynamic>{
            'scene_number': 2,
            'reason': 'Clip file missing on disk: scene_2.mp4',
          },
        ],
      });
      expect(exportInfo.durationSeconds, 8.75);
      expect(exportInfo.segments.length, 1);
      expect(exportInfo.segments.first.extendedBySeconds, 2.75);
      expect(exportInfo.skippedScenes.length, 1);
      expect(exportInfo.skippedScenes.first.sceneNumber, 2);
    });
  });

  group('StudioApiClient Milestone A helpers', () {
    test('clipUrl supports optional cache-busting version', () {
      final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000');
      addTearDown(api.dispose);

      expect(
        api.clipUrl('demo', 'scene_1.mp4'),
        'http://127.0.0.1:8000/projects/demo/clips/scene_1.mp4',
      );
      expect(
        api.clipUrl('demo', 'scene_1.mp4', version: 123456),
        'http://127.0.0.1:8000/projects/demo/clips/scene_1.mp4?v=123456',
      );
    });

    test('non-JSON error body is truncated to 300 chars', () async {
      final longBody = 'x' * 500;
      final mockClient = MockClient(
        (_) async => http.Response(longBody, 502),
      );
      final api = StudioApiClient(client: mockClient);
      addTearDown(api.dispose);

      await expectLater(
        () => api.listProjects(),
        throwsA(
          isA<ApiException>().having(
            (e) => e.message,
            'message',
            allOf(
              startsWith('HTTP 502: '),
              endsWith('...'),
              predicate<String>((m) => m.length <= 320),
            ),
          ),
        ),
      );
    });
  });
}
