import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/subtitles_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone F models & constants', () {
    test('StudioProject parses export settings and validation result', () {
      final project = StudioProject.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'title': 'Demo',
        'export_resolution': '1920x1080',
        'export_fps': 30,
        'export_crf': 21,
        'export_audio_bitrate': '192k',
        'subtitle_mode': 'burn_in',
        'subtitle_style': <String, dynamic>{'font_family': 'Arial', 'font_size': 44},
        'last_export_validation': <String, dynamic>{
          'passed': true,
          'decode_check': 'passed',
          'av_drift_seconds': 0.05,
        },
      });
      expect(project.exportResolution, '1920x1080');
      expect(project.exportFps, 30);
      expect(project.exportCrf, 21);
      expect(project.subtitleMode, 'burn_in');
      expect(project.lastExportValidation?.passed, isTrue);
      expect(project.lastExportValidation?.decodeCheck, 'passed');
    });

    test('SubtitleCue parses fields cleanly', () {
      final cue = SubtitleCue.fromJson(<String, dynamic>{
        'id': 4,
        'project_id': 'demo',
        'scene_number': 2,
        'cue_index': 1,
        'start_seconds': 3.5,
        'end_seconds': 5.8,
        'speaker': 'Hero',
        'text': 'Let us go.',
        'position': 'top',
      });
      expect(cue.speaker, 'Hero');
      expect(cue.position, 'top');
      expect(cue.endSeconds, 5.8);
    });
  });

  testWidgets('SubtitlesPanel expands and displays controls', (tester) async {
    final client = MockClient((req) async {
      return http.Response(jsonEncode(<dynamic>[]), 200);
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
          body: SingleChildScrollView(
            child: SubtitlesPanel(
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
      ),
    );

    await tester.tap(find.text('SUBTITLES — SRT / ASS & STYLING (0)'));
    await tester.pumpAndSettle();

    expect(find.text('Auto-Generate'), findsOneWidget);
    expect(find.text('Background Box'), findsOneWidget);
    expect(find.text('SRT URL'), findsOneWidget);
    expect(find.text('ASS URL'), findsOneWidget);
  });
}
