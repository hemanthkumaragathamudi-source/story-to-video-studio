import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone C models', () {
    test('DOCX is allowed in upload and story extensions', () {
      expect(kAllowedUploadExtensions, contains('docx'));
      expect(kStoryExtensions, contains('docx'));
      expect(isStoryFilename('chapter1.docx'), isTrue);
    });

    test('Character includes accessories and personality in traitSummary', () {
      final c = Character.fromJson(<String, dynamic>{
        'id': 1,
        'project_id': 'demo',
        'name': 'Kira',
        'description': 'Detective',
        'accessories': 'silver watch',
        'personality': 'calm',
      });
      expect(c.accessories, 'silver watch');
      expect(c.personality, 'calm');
      expect(c.traitSummary, contains('Accessories: silver watch'));
      expect(c.traitSummary, contains('Personality: calm'));
    });

    test('DocumentPage, OcrCapabilities, StoryAnalysisRecord parse cleanly', () {
      final caps = OcrCapabilities.fromJson(<String, dynamic>{
        'local_ocr_available': false,
        'engine': null,
        'pdf_text_available': true,
        'pdf_render_available': false,
      });
      expect(caps.pdfTextAvailable, isTrue);
      expect(caps.localOcrAvailable, isFalse);

      final page = DocumentPage.fromJson(<String, dynamic>{
        'id': 5,
        'project_id': 'demo',
        'source_filename': 'ch1.pdf',
        'page_number': 2,
        'page_type': 'scanned',
        'image_path': 'storage/projects/demo/pages/ch1/page_002.png',
        'extracted_text': 'Hero: Hello',
        'reading_order': 'rtl_vertical',
        'ocr_provider': 'manual',
      });
      expect(page.readingOrder, 'rtl_vertical');
      expect(page.pageType, 'scanned');

      final analysis = StoryAnalysisRecord.fromJson(<String, dynamic>{
        'id': 3,
        'project_id': 'demo',
        'provider_used': 'rule_based',
        'analysis': <String, dynamic>{
          'plot_summary': 'A brave escape.',
          'locations': <String>['Tower'],
          'characters': <Map<String, dynamic>>[
            <String, dynamic>{'name': 'Jin'},
          ],
        },
      });
      expect(analysis.plotSummary, 'A brave escape.');
      expect(analysis.locations, <String>['Tower']);
      expect(analysis.characters.length, 1);
    });

    test('Scene and Shot parse review_status', () {
      final scene = Scene.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'scene_number': 1,
        'title': 'Intro',
        'narration': 'Line',
        'visual_prompt': 'Prompt',
        'camera_angle': 'wide shot',
        'duration_seconds': 5,
        'review_status': 'approved',
      });
      expect(scene.reviewStatus, 'approved');

      final shot = Shot.fromJson(<String, dynamic>{
        'id': 9,
        'project_id': 'demo',
        'scene_id': 1,
        'shot_number': 1,
        'description': 'Beat',
        'review_status': 'rejected',
      });
      expect(shot.reviewStatus, 'rejected');
    });
  });

  group('Milestone C API client', () {
    test('analyzeStory and reviewScene call expected endpoints', () async {
      final client = MockClient((http.Request req) async {
        if (req.url.path == '/projects/demo/analyze-story') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'id': 1,
              'project_id': 'demo',
              'provider_used': 'rule_based',
              'analysis': <String, dynamic>{'plot_summary': 'Summary'},
            }),
            200,
          );
        }
        if (req.url.path == '/projects/demo/scenes/1/review') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'project_id': 'demo',
              'scene_number': 1,
              'title': 'Intro',
              'narration': 'Line',
              'visual_prompt': 'Prompt',
              'camera_angle': 'wide shot',
              'duration_seconds': 5,
              'review_status': 'approved',
            }),
            200,
          );
        }
        return http.Response('not found', 404);
      });
      final api = StudioApiClient(client: client);
      addTearDown(api.dispose);

      final rec = await api.analyzeStory(projectId: 'demo');
      expect(rec.plotSummary, 'Summary');

      final reviewed = await api.reviewScene(
        projectId: 'demo',
        sceneNumber: 1,
        status: 'approved',
      );
      expect(reviewed.reviewStatus, 'approved');
    });
  });
}
