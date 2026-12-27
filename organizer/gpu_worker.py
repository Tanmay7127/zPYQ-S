"""Optional Windows GPU worker. Only the isolated .gpu environment imports Paddle."""
import json
import os
import sys

# Keep native framework logging out of the response stream.
if '--check' not in sys.argv:
    channel = os.fdopen(os.dup(sys.stdout.fileno()), 'wb')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
os.environ.setdefault('FLAGS_allocator_strategy','auto_growth')
os.environ.setdefault('PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK','True')

import numpy as np
import paddle
from paddleocr import PaddleOCR

if not paddle.is_compiled_with_cuda() or paddle.device.cuda.device_count()<1:
    raise RuntimeError('No CUDA device detected by PaddlePaddle.')
paddle.set_device('gpu:0')
reader = PaddleOCR(device='gpu:0',text_detection_model_name='PP-OCRv5_mobile_det',
                   text_recognition_model_name='PP-OCRv5_mobile_rec',
                   use_doc_orientation_classify=False,use_doc_unwarping=False,
                   use_textline_orientation=False,text_recognition_batch_size=4)

def recognize(gray):
    image = np.repeat(gray[:,:,None],3,axis=2)
    result = next(iter(reader.predict(input=image)))
    return '\n'.join(result['rec_texts'])[:3500]

if '--check' in sys.argv:
    # Force a real prediction so missing GPU runtime libraries fail at setup.
    import cv2
    sample = np.full((180,600),255,dtype=np.uint8)
    cv2.putText(sample,'Exam May 2025',(24,110),cv2.FONT_HERSHEY_SIMPLEX,2,0,3)
    if not recognize(sample).strip():
        raise RuntimeError('GPU text recognition check returned no text.')
    print('GPU test passed:',paddle.device.get_device(),file=sys.stderr)
else:
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            break
        height,width = map(int,line.split())
        raw = sys.stdin.buffer.read(height*width)
        text = recognize(np.frombuffer(raw,dtype=np.uint8).reshape(height,width))
        channel.write(json.dumps(text).encode('ascii')+b'\n')
        channel.flush()
