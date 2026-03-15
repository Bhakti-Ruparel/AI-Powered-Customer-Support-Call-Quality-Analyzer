"""ETL pipeline: cleaning → preprocessing → feature engineering."""
from . import cleaning, preprocessing, feature_engineering

def run_pipeline(df, is_labelled: bool = True):
    df = cleaning.run(df)
    df = preprocessing.run(df, is_labelled=is_labelled)
    df = feature_engineering.run(df, is_labelled=is_labelled)
    return df
