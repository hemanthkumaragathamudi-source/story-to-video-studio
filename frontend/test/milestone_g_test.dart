import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/services/api_key_storage.dart';
import 'package:frontend/settings_page.dart';
import 'package:frontend/widgets/confirm_dialog.dart';
import 'package:frontend/widgets/jobs_panel.dart';
import 'package:frontend/widgets/shots_section.dart';
import 'package:frontend/widgets/subtitles_panel.dart';
import 'package:frontend/widgets/workflow_strip.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  testWidgets('showConfirmDialog returns false on Cancel and true on Confirm',
      (tester) async {
    bool? result;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (ctx) => Scaffold(
            body: ElevatedButton(
              onPressed: () async {
                result = await showConfirmDialog(
                  ctx,
                  title: 'Delete Test',
                  message: 'Are you sure?',
                );
              },
              child: const Text('Open'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(result, isFalse);

    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    expect(result, isTrue);
  });

  testWidgets('ShotsSection shows reorder buttons and Edit Shot dialog VFX',
      (tester) async {
    Map<String, dynamic>? lastPatch;
    final shotsJson = <Map<String, dynamic>>[
      <String, dynamic>{
        'id': 1,
        'project_id': 'demo',
        'scene_id': 1,
        'shot_number': 1,
        'description': 'Wide opening',
        'camera_movement': 'zoom_in',
        'transition': 'cut',
        'duration_seconds': 3.0,
      },
      <String, dynamic>{
        'id': 2,
        'project_id': 'demo',
        'scene_id': 1,
        'shot_number': 2,
        'description': 'Close reaction',
        'camera_movement': 'pan_left',
        'transition': 'fade',
        'duration_seconds': 2.5,
      },
    ];

    final client = MockClient((req) async {
      if (req.method == 'PATCH' && req.url.path.endsWith('/shots/1')) {
        lastPatch = jsonDecode(req.body) as Map<String, dynamic>;
        return http.Response(jsonEncode(shotsJson[0]), 200);
      }
      return http.Response(jsonEncode(shotsJson), 200);
    });

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ShotsSection(
              api: StudioApiClient(client: client),
              projectId: 'demo',
              sceneNumber: 1,
              surfaceColor: Colors.black,
              subtleColor: Colors.grey.shade900,
              borderColor: Colors.grey.shade700,
              inkColor: Colors.white,
              secondaryColor: Colors.grey.shade300,
              mutedColor: Colors.grey.shade500,
              onChanged: () {},
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('SHOTS'));
    await tester.pumpAndSettle();

    expect(find.byTooltip('Move shot up'), findsNWidgets(2));
    expect(find.byTooltip('Move shot down'), findsNWidgets(2));
    await tester.tap(find.byTooltip('Edit shot & VFX').first);
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('vignette'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('vignette'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Shot'));
    await tester.pumpAndSettle();

    expect(lastPatch?['effects'], equals(<String, bool>{'vignette': true}));
  });

  testWidgets('SubtitlesPanel shows cue count, expand toggle & speaker colors',
      (tester) async {
    final cues = List<Map<String, dynamic>>.generate(
      45,
      (i) => <String, dynamic>{
        'id': i + 1,
        'project_id': 'demo',
        'scene_number': 1,
        'cue_index': i + 1,
        'start_seconds': i.toDouble(),
        'end_seconds': (i + 0.8),
        'speaker': i.isEven ? 'Hero' : 'Villain',
        'text': 'Line ${i + 1}',
      },
    );
    final client = MockClient((req) async {
      return http.Response(jsonEncode(cues), 200);
    });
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
              api: StudioApiClient(client: client),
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

    expect(find.text('PER-SPEAKER ASS COLORS'), findsOneWidget);
    expect(find.text('Hero'), findsOneWidget);
    expect(find.text('Villain'), findsOneWidget);
    expect(find.text('Showing 40 of 45 cues'), findsOneWidget);
    expect(find.text('Show All (45)'), findsOneWidget);

    await tester.tap(find.text('Show All (45)'));
    await tester.pumpAndSettle();
    expect(find.text('Showing 45 of 45 cue(s)'), findsOneWidget);
  });

  testWidgets('JobsPanel formats process_pdf and toggles Show All Jobs',
      (tester) async {
    final jobs = List<StudioJob>.generate(
      8,
      (i) => StudioJob(
        jobId: 'j$i',
        projectId: 'demo',
        jobType: i == 0 ? 'process_pdf' : 'export_video',
        status: 'succeeded',
        progressCurrent: 1,
        progressTotal: 1,
        progressPercent: 100,
        currentStep: 'Done',
      ),
    );

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: JobsPanel(
              jobs: jobs,
              surfaceColor: Colors.black,
              subtleColor: Colors.grey.shade900,
              borderColor: Colors.grey.shade700,
              inkColor: Colors.white,
              secondaryColor: Colors.grey.shade300,
              mutedColor: Colors.grey.shade500,
              onCancel: (_) {},
              onRetry: (_) {},
              onRefresh: () {},
            ),
          ),
        ),
      ),
    );

    expect(find.text('Process PDF'), findsOneWidget);
    expect(find.text('Show All Jobs (8)'), findsOneWidget);

    await tester.tap(find.text('Show All Jobs (8)'));
    await tester.pumpAndSettle();
    expect(find.text('Show Recent (6)'), findsOneWidget);
  });

  testWidgets('WorkflowStrip renders Subtitles pill and fractions at 800x600',
      (tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final project = StudioProject(
      id: 'demo',
      title: 'Demo',
      createdAt: DateTime(2026),
      scenes: const <Scene>[
        Scene(
          projectId: 'demo',
          sceneNumber: 1,
          title: 'S1',
          narration: 'Hi',
          visualPrompt: 'V',
          cameraAngle: 'wide',
          durationSeconds: 3,
          audioPath: 'audio/scene_1.mp3',
        ),
        Scene(
          projectId: 'demo',
          sceneNumber: 2,
          title: 'S2',
          narration: 'Yo',
          visualPrompt: 'V',
          cameraAngle: 'wide',
          durationSeconds: 3,
        ),
      ],
    );

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: WorkflowStrip(
            project: project,
            subtitleCount: 5,
            surfaceColor: Colors.black,
            borderColor: Colors.grey.shade700,
            inkColor: Colors.white,
            mutedColor: Colors.grey.shade500,
          ),
        ),
      ),
    );

    expect(find.text('Audio (1/2)'), findsOneWidget);
    expect(find.text('Render (0/2)'), findsOneWidget);
    expect(find.text('Subtitles (5)'), findsOneWidget);
  });

  testWidgets('SettingsPage prompts on back navigation with unsaved API key',
      (tester) async {
    final storage = _FakeApiKeyStorage();
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (ctx) => Scaffold(
            body: ElevatedButton(
              onPressed: () => Navigator.of(ctx).push(
                MaterialPageRoute<void>(
                  builder: (_) => SettingsPage(
                    themeMode: ThemeMode.dark,
                    onThemeModeChanged: (_) {},
                    apiKeyStorage: storage,
                  ),
                ),
              ),
              child: const Text('Go Settings'),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Go Settings'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField).first, 'test-unsaved-val');
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Back to dashboard'));
    await tester.pumpAndSettle();

    expect(find.text('Unsaved API Key Changes'), findsOneWidget);
    await tester.tap(find.text('Stay'));
    await tester.pumpAndSettle();
    expect(find.text('SETTINGS'), findsOneWidget);

    await tester.tap(find.byTooltip('Back to dashboard'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Discard'));
    await tester.pumpAndSettle();
    expect(find.text('Go Settings'), findsOneWidget);
  });
}

class _FakeApiKeyStorage extends ApiKeyStorage {
  final Map<ApiKeyProvider, String> _data = <ApiKeyProvider, String>{};

  @override
  Future<Map<ApiKeyProvider, String>> loadAll() async =>
      Map<ApiKeyProvider, String>.from(_data);

  @override
  Future<void> saveAll(Map<ApiKeyProvider, String> values) async {
    _data.addAll(values);
  }

  @override
  Future<void> clearKey(ApiKeyProvider provider) async {
    _data.remove(provider);
  }
}
