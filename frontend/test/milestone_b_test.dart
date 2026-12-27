import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone B models', () {
    test('Shot parses movement, transition, SFX, and stale flags', () {
      final shot = Shot.fromJson(<String, dynamic>{
        'id': 7,
        'project_id': 'demo',
        'scene_id': 3,
        'shot_number': 2,
        'description': 'Hero dashes forward',
        'camera_angle': 'low angle',
        'camera_movement': 'pan_right',
        'duration_seconds': 2.5,
        'keyframe_path': 'storage/projects/demo/shots/shot_7.png',
        'clip_path': 'storage/projects/demo/shots/shot_7.mp4',
        'clip_stale': 1,
        'sfx_path': 'storage/projects/demo/shots/shot_7_sfx.wav',
        'transition': 'fade',
      });
      expect(shot.cameraMovement, 'pan_right');
      expect(shot.transition, 'fade');
      expect(shot.clipStale, isTrue);
      expect(shot.sfxFilename, 'shot_7_sfx.wav');
      expect(shot.keyframeFilename, 'shot_7.png');
    });

    test('StudioJob parses active/retry states and progress percent', () {
      final running = StudioJob.fromJson(<String, dynamic>{
        'job_id': 'abc',
        'project_id': 'demo',
        'job_type': 'render_episode',
        'status': 'running',
        'progress_current': 2,
        'progress_total': 4,
        'progress_percent': 50,
        'current_step': 'Rendering Scene 2',
      });
      expect(running.isActive, isTrue);
      expect(running.canRetry, isFalse);
      expect(running.progressPercent, 50);

      final interrupted = StudioJob.fromJson(<String, dynamic>{
        'job_id': 'def',
        'project_id': 'demo',
        'job_type': 'export_video',
        'status': 'interrupted',
        'retry_count': 1,
        'error_message': 'Backend restarted',
      });
      expect(interrupted.isActive, isFalse);
      expect(interrupted.canRetry, isTrue);
      expect(interrupted.retryCount, 1);
    });

    test('ProjectReadiness parses blockers, warnings, and scene entries', () {
      final r = ProjectReadiness.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'total_scenes': 2,
        'ready_clips': 1,
        'stale_clips': 1,
        'missing_assets_count': 1,
        'failed_jobs_count': 1,
        'active_jobs_count': 0,
        'can_export': true,
        'warnings': <String>['Scene 2 outdated'],
        'scenes': <Map<String, dynamic>>[
          <String, dynamic>{
            'scene_number': 1,
            'title': 'Intro',
            'has_keyframe': true,
            'has_audio': true,
            'has_clip': true,
            'shot_count': 2,
          },
        ],
      });
      expect(r.canExport, isTrue);
      expect(r.staleClips, 1);
      expect(r.scenes.first.shotCount, 2);
    });
  });

  group('Milestone B API client', () {
    test('enqueueJob handles 202 and surfaces 409 conflict cleanly', () async {
      final client202 = MockClient(
        (_) async => http.Response(
          jsonEncode(<String, dynamic>{
            'job_id': 'j1',
            'project_id': 'demo',
            'job_type': 'render_episode',
            'status': 'queued',
            'progress_current': 0,
            'progress_total': 1,
            'progress_percent': 0,
          }),
          202,
        ),
      );
      final api202 = StudioApiClient(client: client202);
      addTearDown(api202.dispose);
      final job = await api202.enqueueJob(
        projectId: 'demo',
        jobType: 'render_episode',
      );
      expect(job.jobId, 'j1');

      final client409 = MockClient(
        (_) async => http.Response(
          jsonEncode(<String, dynamic>{'detail': 'Already running'}),
          409,
        ),
      );
      final api409 = StudioApiClient(client: client409);
      addTearDown(api409.dispose);
      await expectLater(
        () => api409.enqueueJob(projectId: 'demo', jobType: 'render_episode'),
        throwsA(
          isA<ApiException>().having((e) => e.statusCode, 'statusCode', 409),
        ),
      );
    });
  });
}
