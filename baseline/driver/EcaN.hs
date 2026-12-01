-- AE Lab baseline driver for ECA tasks with any number of cells.
--
-- Evans's `solve eca` fixes the number of cells at 11. This entry point calls the same
-- upstream template constructor (template_eca_n) with the number of cells as a parameter and
-- iterates exactly as upstream's solve_eca_iteratively does: templates with 0 to 8 causal
-- rules, stopping at the first template that has a solution. It imports the unmodified
-- upstream modules Interpretation and SolveTemplates; nothing of them is copied here.
module Main where

import qualified Control.Exception as Exception
import qualified System.Environment as Env
import qualified System.Process as Process

import Interpretation
import SolveTemplates

main :: IO ()
main = do
    args <- Env.getArgs
    case args of
        [n, dir, f] -> iter (read n) dir f [0 .. 8]
        _ -> putStrLn "usage: ecan <cells> <data dir> <file.lp>"

iter :: Int -> String -> String -> [Int] -> IO ()
iter _ _ f [] = putStrLn ("Unable to solve " ++ f)
iter n dir f (k : ks) = do
    putStrLn ("Using " ++ show k ++ " causes rules")
    let t = (template_eca_n False n) { num_causes_rules = k }
    (_, command, results) <- do_template False t dir f
    Exception.catch (Process.callCommand command) ignore
    l <- readFile results
    case get_answers (lines l) [] of
        [] -> iter n dir f ks
        _ -> putStrLn "Solution found."

ignore :: Exception.SomeException -> IO ()
ignore _ = return ()
