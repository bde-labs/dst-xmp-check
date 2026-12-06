"""IPTC NewsCodes Digital Source Type, © IPTC, CC BY 4.0, https://cv.iptc.org/newscodes/digitalsourcetype (release 2024-10-23)"""

BASE = 'http://cv.iptc.org/newscodes/digitalsourcetype/'
ACTIVE = frozenset(('digitalCapture', 'computationalCapture', 'negativeFilm', 'positiveFilm', 'print', 'humanEdits', 'compositeWithTrainedAlgorithmicMedia', 'algorithmicallyEnhanced', 'digitalCreation', 'dataDrivenMedia', 'trainedAlgorithmicMedia', 'algorithmicMedia', 'screenCapture', 'virtualRecording', 'composite', 'compositeCapture', 'compositeSynthetic'))
RETIRED = {'minorHumanEdits': 'Use humanEdits instead', 'digitalArt': 'Use digitalCreation instead', 'softwareImage': 'Use more specific terms instead; Use trainedAlgorithmicMedia or algorithmicMedia instead'}
C2PA_ONLY = frozenset(('http://c2pa.org/digitalsourcetype/empty', 'http://c2pa.org/digitalsourcetype/trainedAlgorithmicData'))
AI_TERMS = frozenset(('trainedAlgorithmicMedia', 'compositeWithTrainedAlgorithmicMedia', 'compositeSynthetic'))
AI_CREATOR_EMPTY = frozenset(('trainedAlgorithmicMedia', 'compositeSynthetic'))
