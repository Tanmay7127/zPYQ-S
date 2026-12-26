"""Generate original synthetic test PDFs; never touches existing folders."""
from pathlib import Path
import argparse
import json
import shutil
import fitz

EXAMPLE = """Example Technical University
Program: B.Tech Data Science
Semester: IV
Subject: Statistics for Data Science
Subject Code: DS401
End Semester Examination - Winter {year}
2023 Pattern
Maximum Marks: 60
Q1. Explain the concept of hypothesis testing. [5]
Q2. Define probability distribution and give an example. (6 marks)
Q3. Explain regression analysis and its assumptions. (4 marks)
Q4. Describe the normal distribution with its parameters.
"""
OTHER = """Example Technical University
Program: B.Tech Computer Engineering
Semester: III
Subject: Data Structures
Subject Code: CS301
Mid Semester Examination - Summer 2025
Maximum Marks: 30
Q1. Compare stacks and queues with applications. [5]
Q2. Describe traversal of a binary search tree. [5]
Q3. Explain linked list insertion with an example. [5]
"""
def make(path,body,raster=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    with fitz.open() as doc:
        p=doc.new_page(); y=66
        for line in body.splitlines():
            p.insert_text((48,y),line,fontsize=12); y+=24
        if raster:
            img=p.get_pixmap(matrix=fitz.Matrix(2,2)).tobytes("png")
            with fitz.open() as scan:
                q=scan.new_page(width=p.rect.width,height=p.rect.height); q.insert_image(q.rect,stream=img)
                scan.save(str(path))
        else: doc.save(str(path))
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",nargs="?",default="demo_papers")
    dest=Path(parser.parse_args().destination).resolve()
    if dest.exists(): raise SystemExit(f"Refusing to touch existing folder: {dest}")
    dest.mkdir(parents=True)
    make(dest/"downloads"/"scan01.pdf",EXAMPLE.format(year=2025))
    make(dest/"downloads"/"old"/"unnamed_2024.pdf",EXAMPLE.format(year=2024))
    make(dest/"shared"/"statistics_2024_answer_key.pdf",EXAMPLE.format(year=2024).split("Maximum Marks:")[0]+
         "Official Answer Key\nQ1. A statistical method for evaluating a claim.\nQ2. A distribution assigns probabilities to outcomes.\nQ3. Regression estimates a relationship.\nQ4. A normal distribution is specified by mean and variance.")
    shutil.copyfile(dest/"downloads"/"scan01.pdf",dest/"duplicate.pdf")
    make(dest/"shared"/"A3.pdf",OTHER)
    make(dest/"shared"/"image_only.pdf",EXAMPLE.format(year=2023),raster=True)
    make(dest/"documents"/"syllabus.pdf","Syllabus\nSubject: Statistics for Data Science\nUnit I: Probability distribution; normal distribution\nUnit II: Hypothesis testing; regression analysis")
    print(f"Generated 7 fictional PDFs in {dest}\nScan this folder in Vault. Use a separate destination such as {dest.parent/'organized_demo'}.")
if __name__=="__main__": main()
