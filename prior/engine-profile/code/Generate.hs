-- Entry point into the unmodified modules of the original engine: writes the program files
-- that the engine generates for one cellular-automaton task and one template, and stops there.
-- usage: generate RUN_DIR INPUT.lp CAUSAL_RULES   (RUN_DIR holds data/eca/INPUT.lp)
module Main where

import Interpretation
import SolveTemplates
import System.Directory (createDirectoryIfMissing, setCurrentDirectory)
import System.Environment (getArgs)

main :: IO ()
main = do
    [out, input, rules] <- getArgs
    setCurrentDirectory out
    createDirectoryIfMissing True "temp"
    let t = snd (make_eca_template False input (read rules))
    _ <- do_template False t "data/eca" input
    return ()
