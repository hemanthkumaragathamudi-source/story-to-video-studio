import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/scene_characters_section.dart';
import 'package:frontend/widgets/video_prepare_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Stage 5 models JSON parsing', () {
    test('SceneCharacterAssignment, Suggestion, Bundle & VideoPrepareResult', () {
      final assign = SceneCharacterAssignment.fromJson(<String, dynamic>{
        'id': 4,
        'project_id': 'demo',
        'scene_id': 2,
        'character_id': 7,
        'character_name': 'Sora',
        'outfit_id': 3,
        'consistency_mode': 'custom',
        'consistency_override': 'custom',
        'appearance_override': 'Wet cloak',
        'resolved_outfit_id': 3,
        'resolved_outfit_name': 'Battle',
        'reference_count': 3,
      });
      expect(assign.characterName, 'Sora');
      expect(assign.resolvedOutfitName, 'Battle');
      expect(assign.appearanceOverride, 'Wet cloak');
      expect(assign.referenceCount, 3);

      final sugg = CharacterSuggestion.fromJson(<String, dynamic>{
        'character_id': 8,
        'name': 'Kiri',
        'match_count': 2,
        'already_assigned': false,
      });
      expect(sugg.name, 'Kiri');
      expect(sugg.matchCount, 2);
      expect(sugg.alreadyAssigned, isFalse);

      final bundle = SceneReferenceBundle.fromJson(<String, dynamic>{
        'scene_id': 2,
        'prompt_text': 'Sora on rooftop',
        'reference_images': <Map<String, dynamic>>[
          <String, dynamic>{
            'character_id': 7,
            'character_name': 'Sora',
            'ref_id': 11,
            'image_path': 'storage/projects/demo/characters/sora_face.png',
            'category': 'face',
            'is_primary': true,
          },
        ],
        'warnings': <String>['Minor warning'],
      });
      expect(bundle.promptText, 'Sora on rooftop');
      expect(bundle.referenceImages.single.filename, 'sora_face.png');
      expect(bundle.warnings.single, 'Minor warning');

      final prep = VideoPrepareResult.fromJson(<String, dynamic>{
        'scene_id': 2,
        'provider_id': 'runway',
        'capabilities': <String, dynamic>{
          'supports_image_to_video': true,
          'supports_multi_reference': false,
          'max_reference_images': 1,
          'supports_character_identity': false,
        },
        'request_preview': <String, dynamic>{
          'prompt_text': 'Rainy bridge',
          'reference_image_paths': <String>['a.png', 'b.png'],
        },
        'validation': <String, dynamic>{
          'valid': false,
          'errors': <String>['Too many refs'],
          'warnings': <String>['Negative prompt ignored'],
          'fallback_suggestion': 'Use ffmpeg image_to_video',
        },
        'estimated_cost_usd': 0.25,
        'requires_paid_approval': true,
        'blocked_by_offline': true,
      });
      expect(prep.validation.valid, isFalse);
      expect(prep.capabilities.maxReferenceImages, 1);
      expect(prep.estimatedCostUsd, 0.25);
      expect(prep.blockedByOffline, isTrue);
    });
  });

  testWidgets(
      'SceneCharactersSection renders assignments, suggestions review & confirmed delete',
      (WidgetTester tester) async {
    int deleteCalls = 0;
    final mockClient = MockClient((http.Request request) async {
      if (request.method == 'GET' &&
          request.url.path.endsWith('/scenes/2/characters')) {
        return http.Response(
          jsonEncode(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 10,
              'project_id': 'demo',
              'scene_id': 2,
              'character_id': 7,
              'character_name': 'Sora',
              'consistency_mode': 'locked',
              'resolved_outfit_name': 'Battle',
              'appearance_override': 'Cloak torn',
              'reference_count': 2,
            },
          ]),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (request.method == 'GET' &&
          request.url.path.endsWith('/scenes/2/characters/suggest')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'scene_id': 2,
            'suggestions': <Map<String, dynamic>>[
              <String, dynamic>{
                'character_id': 8,
                'name': 'Kiri',
                'match_count': 2,
                'already_assigned': false,
              },
            ],
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (request.method == 'DELETE') {
        deleteCalls++;
        return http.Response(
          jsonEncode(<String, dynamic>{'deleted': true, 'assignment_id': 10}),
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
            child: SceneCharactersSection(
              api: api,
              projectId: 'demo',
              sceneId: 2,
              initiallyExpanded: true,
              projectCharacters: const <Character>[
                Character(id: 7, projectId: 'demo', name: 'Sora', description: 'Lead'),
                Character(id: 8, projectId: 'demo', name: 'Kiri', description: 'Rival'),
              ],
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

    expect(find.text('Sora'), findsOneWidget);
    expect(find.text('Cloak torn'), findsOneWidget);

    await tester.tap(find.text('Suggest from Text'));
    await tester.pumpAndSettle();
    expect(find.text('Assign Kiri (2x)'), findsOneWidget);

    // Delete requires confirmation dialog.
    await tester.tap(find.byTooltip('Remove assignment'));
    await tester.pumpAndSettle();
    expect(find.text('Remove Character from Scene'), findsOneWidget);
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    expect(deleteCalls, 1);
  });

  testWidgets(
      'VideoPreparePanel renders dry-run errors and FFmpeg notice at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final mockClient = MockClient((http.Request request) async {
      if (request.method == 'POST' &&
          request.url.path.endsWith('/scenes/2/video/prepare')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'scene_id': 2,
            'provider_id': 'ffmpeg',
            'capabilities': <String, dynamic>{
              'supports_image_to_video': true,
              'supports_multi_reference': false,
              'max_reference_images': 0,
              'supports_character_identity': false,
              'supports_negative_prompt': false,
            },
            'request_preview': <String, dynamic>{
              'prompt_text': 'Bridge scene',
              'reference_image_paths': <String>['a.png'],
            },
            'validation': <String, dynamic>{
              'valid': false,
              'errors': <String>['Provider ffmpeg supports at most 0 reference image(s)'],
              'warnings': <String>['Negative prompt ignored'],
              'fallback_suggestion': 'Animate a static keyframe via image_to_video',
            },
            'estimated_cost_usd': 0.0,
            'requires_paid_approval': false,
            'blocked_by_offline': false,
            'blocked_by_production_mode': false,
            'would_exceed_budget': false,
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
              sceneId: 2,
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

    await tester.tap(find.text('Prepare / Validate (Dry Run \$0.00)'));
    await tester.pumpAndSettle();

    expect(find.textContaining('ERROR: Provider ffmpeg supports at most 0'), findsOneWidget);
    expect(find.textContaining('not AI video generation'), findsOneWidget);
    expect(find.textContaining('Fallback: Animate a static keyframe'), findsOneWidget);
    expect(find.text('Render Local FFmpeg Clip'), findsOneWidget);
  });
}
